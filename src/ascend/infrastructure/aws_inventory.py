"""Daily AWS inventory + cost snapshot.

Collects the billable/structural resources in every enabled region, links them into
a small graph (CloudFront -> S3, EventBridge -> Lambda, alarm -> SNS, EC2 -> EIP/EBS),
and attaches Cost Explorer actuals. Cost Explorer bills $0.01 per request, so one
snapshot makes exactly one Cost Explorer call; everything else is free read-only API.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

HOURS_PER_MONTH = 730

# Approximate on-demand prices (USD). Only resources that bill by the hour/GB appear
# here; usage-billed services (S3, CloudFront, Lambda) are covered by Cost Explorer.
EC2_HOURLY = {
    "t4g.nano": 0.0042,
    "t4g.micro": 0.0084,
    "t4g.small": 0.0168,
    "t4g.medium": 0.0336,
    "t3.nano": 0.0052,
    "t3.micro": 0.0104,
    "t3.small": 0.0208,
    "t3.medium": 0.0416,
    "t2.micro": 0.0116,
    "t2.small": 0.023,
}
REGION_PRICE_FACTOR = {"eu-central-1": 1.15, "sa-east-1": 1.6, "us-east-1": 1.0, "us-east-2": 1.0}
EBS_GB_MONTH = {"gp3": 0.08, "gp2": 0.10, "standard": 0.05}
PUBLIC_IPV4_HOURLY = 0.005
NAT_HOURLY = 0.045
LB_HOURLY = 0.0225


def _project(name: str) -> str:
    for sep in ("-", "/", "_", "."):
        name = name.strip(sep)
    head = name.replace("/", "-").replace("_", "-").split("-")[0]
    return head.lower() or "misc"


class AwsInventoryCollector:
    def __init__(self, snapshot_dir: Path, profile: str | None = None, credit_total: float = 100.0):
        import boto3

        self.session = boto3.Session(profile_name=profile)
        self.snapshot_dir = snapshot_dir
        self.credit_total = credit_total
        self.nodes: dict[str, dict[str, Any]] = {}
        self.edges: list[dict[str, str]] = []
        self.errors: list[str] = []

    # --- graph helpers ---

    def _node(
        self,
        node_id: str,
        kind: str,
        name: str,
        region: str,
        monthly: float | None = None,
        detail: str = "",
        project: str | None = None,
    ) -> None:
        self.nodes[node_id] = {
            "id": node_id,
            "kind": kind,
            "name": name,
            "region": region,
            "project": project or _project(name),
            "detail": detail,
            "monthly_estimate": round(monthly, 2) if monthly is not None else None,
        }

    def _edge(self, src: str, dst: str, label: str = "") -> None:
        self.edges.append({"from": src, "to": dst, "label": label})

    def _client(self, service: str, region: str = "us-east-1") -> Any:
        return self.session.client(service, region_name=region)

    def _safe(self, label: str, fn: Any, *args: Any) -> None:
        try:
            fn(*args)
        except Exception as exc:  # one failing API must not hide the rest
            self.errors.append(f"{label}: {exc}")

    # --- regional collectors ---

    def _ec2(self, region: str) -> None:
        ec2 = self._client("ec2", region)
        factor = REGION_PRICE_FACTOR.get(region, 1.1)
        for res in ec2.describe_instances()["Reservations"]:
            for inst in res["Instances"]:
                if inst["State"]["Name"] == "terminated":
                    continue
                tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
                name = tags.get("Name", inst["InstanceId"])
                running = inst["State"]["Name"] == "running"
                hourly = EC2_HOURLY.get(inst["InstanceType"])
                monthly = hourly * factor * HOURS_PER_MONTH if hourly and running else 0.0
                self._node(
                    inst["InstanceId"],
                    "ec2",
                    name,
                    region,
                    monthly,
                    f"{inst['InstanceType']} · {inst['State']['Name']}",
                )
                for bdm in inst.get("BlockDeviceMappings", []):
                    if "Ebs" in bdm:
                        self._edge(inst["InstanceId"], bdm["Ebs"]["VolumeId"], "disk")
        for vol in ec2.describe_volumes()["Volumes"]:
            attached = vol["Attachments"][0]["InstanceId"] if vol["Attachments"] else None
            name = self.nodes.get(attached or "", {}).get("name", vol["VolumeId"])
            monthly = vol["Size"] * EBS_GB_MONTH.get(vol["VolumeType"], 0.1) * factor
            self._node(
                vol["VolumeId"],
                "ebs",
                name,
                region,
                monthly,
                f"{vol['Size']} GB {vol['VolumeType']}" + ("" if attached else " · UNATTACHED"),
            )
        for addr in ec2.describe_addresses()["Addresses"]:
            node_id = addr.get("AllocationId", addr["PublicIp"])
            inst = addr.get("InstanceId")
            name = self.nodes.get(inst or "", {}).get("name", addr["PublicIp"])
            self._node(
                node_id,
                "eip",
                name,
                region,
                PUBLIC_IPV4_HOURLY * HOURS_PER_MONTH,
                addr["PublicIp"] + ("" if inst else " · UNATTACHED"),
            )
            if inst:
                self._edge(node_id, inst, "public ip")
        for nat in ec2.describe_nat_gateways()["NatGateways"]:
            if nat["State"] != "deleted":
                self._node(
                    nat["NatGatewayId"],
                    "nat",
                    nat["NatGatewayId"],
                    region,
                    NAT_HOURLY * factor * HOURS_PER_MONTH,
                    nat["State"],
                )

    def _lambda(self, region: str) -> None:
        for page in self._client("lambda", region).get_paginator("list_functions").paginate():
            for fn in page["Functions"]:
                self._node(
                    fn["FunctionArn"],
                    "lambda",
                    fn["FunctionName"],
                    region,
                    None,
                    f"{fn.get('Runtime', 'image')} · {fn['MemorySize']} MB",
                )

    def _events(self, region: str) -> None:
        events = self._client("events", region)
        for rule in events.list_rules()["Rules"]:
            self._node(
                rule["Arn"],
                "schedule",
                rule["Name"],
                region,
                0.0,
                rule.get("ScheduleExpression", "event pattern"),
            )
            for target in events.list_targets_by_rule(Rule=rule["Name"])["Targets"]:
                self._edge(rule["Arn"], target["Arn"], "triggers")

    def _alarms(self, region: str) -> None:
        for alarm in self._client("cloudwatch", region).describe_alarms()["MetricAlarms"]:
            self._node(
                alarm["AlarmArn"],
                "alarm",
                alarm["AlarmName"],
                region,
                0.1,
                f"{alarm['MetricName']} · {alarm['StateValue']}",
            )
            for dim in alarm.get("Dimensions", []):
                if dim["Name"] == "FunctionName":
                    for node in self.nodes.values():
                        if node["kind"] == "lambda" and node["name"] == dim["Value"]:
                            self._edge(node["id"], alarm["AlarmArn"], "watched by")
            for action in alarm.get("AlarmActions", []):
                self._edge(alarm["AlarmArn"], action, "notifies")

    def _sns(self, region: str) -> None:
        for topic in self._client("sns", region).list_topics()["Topics"]:
            arn = topic["TopicArn"]
            self._node(arn, "sns", arn.rsplit(":", 1)[-1], region, 0.0)

    def _ssm(self, region: str) -> None:
        for param in self._client("ssm", region).describe_parameters()["Parameters"]:
            self._node(
                f"ssm:{region}:{param['Name']}",
                "parameter",
                param["Name"],
                region,
                0.0,
                param["Type"],
            )

    def _rds_elb(self, region: str) -> None:
        for db in self._client("rds", region).describe_db_instances()["DBInstances"]:
            self._node(
                db["DBInstanceArn"],
                "rds",
                db["DBInstanceIdentifier"],
                region,
                None,
                f"{db['DBInstanceClass']} · {db['Engine']}",
            )
        for lb in self._client("elbv2", region).describe_load_balancers()["LoadBalancers"]:
            self._node(
                lb["LoadBalancerArn"],
                "load-balancer",
                lb["LoadBalancerName"],
                region,
                LB_HOURLY * HOURS_PER_MONTH,
                lb["Type"],
            )

    def _region(self, region: str) -> None:
        for label, fn in (
            ("ec2", self._ec2),
            ("lambda", self._lambda),
            ("sns", self._sns),
            ("ssm", self._ssm),
            ("rds/elb", self._rds_elb),
        ):
            self._safe(f"{region} {label}", fn, region)
        # events and alarms link to lambdas/topics, so they run after those exist
        self._safe(f"{region} events", self._events, region)
        self._safe(f"{region} alarms", self._alarms, region)

    # --- global collectors ---

    def _s3(self) -> None:
        s3 = self._client("s3")
        for bucket in s3.list_buckets()["Buckets"]:
            region = (
                s3.get_bucket_location(Bucket=bucket["Name"])["LocationConstraint"] or "us-east-1"
            )
            self._node(f"s3:{bucket['Name']}", "s3", bucket["Name"], region, None)

    def _cloudfront(self) -> None:
        cf = self._client("cloudfront")
        for dist in cf.list_distributions()["DistributionList"].get("Items") or []:
            aliases = dist.get("Aliases", {}).get("Items") or []
            name = aliases[0] if aliases else dist["DomainName"]
            self._node(
                dist["ARN"], "cloudfront", name, "global", None, dist["DomainName"], project=None
            )
            for origin in dist["Origins"]["Items"]:
                bucket = origin["DomainName"].split(".s3")[0]
                if f"s3:{bucket}" in self.nodes:
                    self._edge(dist["ARN"], f"s3:{bucket}", "origin")
                    self.nodes[dist["ARN"]]["project"] = self.nodes[f"s3:{bucket}"]["project"]
            assoc = dist["DefaultCacheBehavior"].get("FunctionAssociations", {}).get("Items") or []
            for fa in assoc:
                fname = fa["FunctionARN"].rsplit("/", 1)[-1]
                self._node(fa["FunctionARN"], "cf-function", fname, "global", 0.0, fa["EventType"])
                self._edge(dist["ARN"], fa["FunctionARN"], fa["EventType"])

    # --- costs ---

    def _costs(self) -> dict[str, Any]:
        today = date.today()
        start = (today.replace(day=1) - timedelta(days=330)).replace(day=1)
        ce = self._client("ce")
        result = ce.get_cost_and_usage(
            TimePeriod={"Start": start.isoformat(), "End": (today + timedelta(days=1)).isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            GroupBy=[
                {"Type": "DIMENSION", "Key": "SERVICE"},
                {"Type": "DIMENSION", "Key": "RECORD_TYPE"},
            ],
        )
        months = []
        credits_used = 0.0
        for period in result["ResultsByTime"]:
            by_service: dict[str, float] = {}
            credit = 0.0
            for group in period["Groups"]:
                service, record = group["Keys"]
                amount = float(group["Metrics"]["UnblendedCost"]["Amount"])
                if record in ("Credit", "Refund"):
                    credit += amount
                elif record != "Tax" or amount:
                    by_service[service] = by_service.get(service, 0.0) + amount
            gross = sum(by_service.values())
            credits_used += -credit
            months.append(
                {
                    "month": period["TimePeriod"]["Start"][:7],
                    "gross": round(gross, 2),
                    "credits": round(credit, 2),
                    "net": round(gross + credit, 2),
                    "by_service": {
                        k: round(v, 4)
                        for k, v in sorted(by_service.items(), key=lambda kv: -kv[1])
                        if v >= 0.005
                    },
                }
            )
        current = months[-1] if months else {"gross": 0.0}
        days_in_month = (
            (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        ).day
        projection = current["gross"] / today.day * days_in_month if today.day else 0.0
        return {
            "months": months,
            "mtd_gross": current["gross"],
            "month_projection": round(projection, 2),
            "credits_used": round(credits_used, 2),
            "credits_remaining": round(self.credit_total - credits_used, 2),
        }

    def _budget(self) -> list[dict[str, Any]]:
        account = self._client("sts").get_caller_identity()["Account"]
        budgets = self._client("budgets").describe_budgets(AccountId=account).get("Budgets", [])
        return [
            {
                "name": b["BudgetName"],
                "limit": float(b["BudgetLimit"]["Amount"]),
                "actual": float(
                    b.get("CalculatedSpend", {}).get("ActualSpend", {}).get("Amount", 0)
                ),
                "forecast": float(
                    b.get("CalculatedSpend", {}).get("ForecastedSpend", {}).get("Amount", 0)
                ),
            }
            for b in budgets
        ]

    # --- entry point ---

    def collect(self, with_costs: bool = True) -> dict[str, Any]:
        account = self._client("sts").get_caller_identity()["Account"]
        regions = [r["RegionName"] for r in self._client("ec2").describe_regions()["Regions"]]
        self._safe("s3", self._s3)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(self._region, regions))
        self._safe("cloudfront", self._cloudfront)
        # drop edges whose endpoints were never discovered (e.g. targets in other accounts)
        self.edges = [e for e in self.edges if e["from"] in self.nodes and e["to"] in self.nodes]
        # fold stray groups (e.g. /uptime/* params) into the project whose names mention them
        projects = {n["project"] for n in self.nodes.values()}
        for project in projects:
            members = [n for n in self.nodes.values() if n["project"] == project]
            owner = next(
                (
                    n["project"]
                    for n in self.nodes.values()
                    if n["project"] != project and project in n["name"].lower()
                ),
                None,
            )
            if owner and all(n["kind"] == "parameter" for n in members):
                for n in members:
                    n["project"] = owner

        snapshot: dict[str, Any] = {
            "taken_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "account": account,
            "nodes": sorted(
                self.nodes.values(), key=lambda n: (n["project"], n["kind"], n["name"])
            ),
            "edges": self.edges,
            "estimated_monthly_fixed": round(
                sum(n["monthly_estimate"] or 0 for n in self.nodes.values()), 2
            ),
            "costs": None,
            "budgets": [],
            "errors": self.errors,
        }
        if with_costs:
            try:
                costs = self._costs()
                # month-to-date projection undercounts resources created mid-month, so the
                # forward run-rate is whichever is larger: that or the fixed-cost estimate
                run_rate = max(costs["month_projection"], snapshot["estimated_monthly_fixed"])
                costs["run_rate"] = round(run_rate, 2)
                costs["credit_months_left"] = (
                    round(costs["credits_remaining"] / run_rate, 1) if run_rate else None
                )
                snapshot["costs"] = costs
            except Exception as exc:
                self.errors.append(f"cost explorer: {exc}")
        try:
            snapshot["budgets"] = self._budget()
        except Exception as exc:
            self.errors.append(f"budgets: {exc}")
        return snapshot

    def save(self, snapshot: dict[str, Any]) -> Path:
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        path = self.snapshot_dir / f"snapshot-{snapshot['taken_at'][:10]}.json"
        text = json.dumps(snapshot, indent=2)
        path.write_text(text)
        (self.snapshot_dir / "latest.json").write_text(text)
        return path


def load_latest_snapshot(snapshot_dir: Path) -> dict[str, Any] | None:
    path = snapshot_dir / "latest.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def render_diagram(snapshot: dict[str, Any]) -> list[tuple[str, Any]]:
    """Return (title, rich Tree) per project; roots are nodes with no incoming edge."""
    from rich.tree import Tree

    nodes = {n["id"]: n for n in snapshot["nodes"]}
    children: dict[str, list[tuple[str, str]]] = {}
    has_parent: set[str] = set()
    for edge in snapshot["edges"]:
        children.setdefault(edge["from"], []).append((edge["to"], edge["label"]))
        has_parent.add(edge["to"])

    def line(node: dict[str, Any], label: str) -> str:
        arrow = f"[green]{label} →[/green] " if label else ""
        cost = node["monthly_estimate"]
        cost_txt = f"  [yellow]~${cost:.2f}/mo[/yellow]" if cost else ""
        detail = (
            f"  [dim]{node['detail']}[/dim]"
            if node["detail"] and node["detail"] != node["name"]
            else ""
        )
        region = "" if node["region"] == "global" else f" [dim]({node['region']})[/dim]"
        kind = f"[bold cyan]{node['kind'].upper()}[/bold cyan]"
        return f"{arrow}{kind} {node['name']}{region}{detail}{cost_txt}"

    def walk(parent: Any, node_id: str, label: str, seen: set[str]) -> None:
        branch = parent.add(line(nodes[node_id], label))
        if node_id in seen:
            return
        seen.add(node_id)
        for kid, kid_label in children.get(node_id, []):
            walk(branch, kid, kid_label, seen)

    rendered = []
    for project in dict.fromkeys(n["project"] for n in snapshot["nodes"]):
        members = [n for n in snapshot["nodes"] if n["project"] == project]
        total = sum(n["monthly_estimate"] or 0 for n in members)
        title = f"{project.upper()}  ~${total:.2f}/mo fixed"
        tree = Tree(f"[bold green]{title}[/bold green]", guide_style="green")
        seen: set[str] = set()
        for node in members:
            if node["id"] not in has_parent:
                walk(tree, node["id"], "", seen)
        rendered.append((title, tree))
    return rendered
