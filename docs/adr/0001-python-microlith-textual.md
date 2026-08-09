# ADR 0001: Python microlith and Textual terminal client

Status: accepted

## Context
The product requires an Android client and a sophisticated terminal application. Rapid delivery, strong terminal interaction, and compatibility with existing Rich-based animation patterns are priorities.

## Decision
Use Python for the microlith, CLI, API, and Textual TUI. Use Kotlin/Compose for Android. Share contracts rather than source models.

## Consequences
The terminal stack gains a mature reactive application framework and rapid iteration. Cross-language DTOs require a versioned OpenAPI contract. Domain behavior remains server-side and is not duplicated in Android.
