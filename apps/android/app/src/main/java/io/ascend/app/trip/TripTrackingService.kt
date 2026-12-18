package io.ascend.app.trip

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.IBinder
import android.os.Looper
import io.ascend.app.MainActivity
import io.ascend.app.data.AscendApiClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.OffsetDateTime
import java.time.ZoneId
import java.util.ArrayDeque

/**
 * Shares the phone's position with the Ascend server during a road trip, alongside whatever
 * app is navigating. GNSS fixes are taken every minute; every two minutes the newest one is
 * posted. Fixes that cannot be sent (no signal) are queued and flushed oldest-first later,
 * each with its own timestamp, so the server's delay log stays correct.
 */
class TripTrackingService : Service(), LocationListener {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val api = AscendApiClient()
    private var latest: Location? = null
    private val queue = ArrayDeque<JSONObject>()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        createChannel()
        val notification = buildNotification("Compartilhando posição da viagem…")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        startLocation()
        _running.value = true
        scope.launch { loop() }
        return START_STICKY
    }

    @SuppressLint("MissingPermission")
    private fun startLocation() {
        val manager = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        for (provider in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)) {
            if (manager.isProviderEnabled(provider)) {
                runCatching { manager.requestLocationUpdates(provider, 60_000L, 50f, this, Looper.getMainLooper()) }
            }
        }
    }

    override fun onLocationChanged(location: Location) {
        val current = latest
        // prefer GNSS; accept a network fix only if it is clearly newer or GNSS is missing
        if (current == null || location.provider == LocationManager.GPS_PROVIDER ||
            location.time - current.time > 120_000) {
            latest = location
        }
    }

    private suspend fun loop() {
        var lastSentTime = 0L
        while (true) {
            latest?.takeIf { it.time != lastSentTime }?.let { fix ->
                lastSentTime = fix.time
                synchronized(queue) {
                    queue.addLast(JSONObject().apply {
                        put("lat", fix.latitude)
                        put("lon", fix.longitude)
                        if (fix.hasAccuracy()) put("accuracy_m", fix.accuracy.toDouble())
                        if (fix.hasSpeed()) put("speed_mps", fix.speed.toDouble())
                        put("time", OffsetDateTime.ofInstant(java.time.Instant.ofEpochMilli(fix.time), ZoneId.systemDefault()).toString())
                    })
                    while (queue.size > MAX_QUEUE) queue.removeFirst()
                }
            }
            flush()
            delay(INTERVAL_MS)
        }
    }

    private fun flush() {
        while (true) {
            val next = synchronized(queue) { queue.peekFirst() } ?: return
            val status = runCatching { api.postTripPosition(next) }.getOrElse {
                val pending = synchronized(queue) { queue.size }
                updateNotification("Sem conexão · $pending posições na fila")
                return
            }
            synchronized(queue) { queue.pollFirst() }
            _status.value = status
            updateNotification(describe(status))
        }
    }

    private fun describe(s: JSONObject): String {
        if (s.optBoolean("arrived")) return "Chegou: ${s.optString("destination")}"
        val delay = s.optInt("delay_min")
        val delayText = when {
            delay > 5 -> " · +$delay min"
            delay < -5 -> " · $delay min"
            else -> ""
        }
        val eta = s.optString("eta").let { if (it.length >= 16) it.substring(11, 16) else "?" }
        val warn = s.optJSONArray("warnings")?.optJSONObject(0)?.let { w ->
            " · ${w.optString("warning")} km ${w.optDouble("km").toInt()} (${w.optString("eta").takeLast(5)})"
        } ?: ""
        return "km ${s.optDouble("km_done").toInt()}/${s.optDouble("km_total").toInt()} · chegada ~$eta$delayText$warn"
    }

    private fun createChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "Viagem", NotificationManager.IMPORTANCE_LOW))
    }

    private fun buildNotification(text: String): Notification {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, TripTrackingService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("Ascend · viagem")
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null, "Parar", stop).build())
            .build()
    }

    private fun updateNotification(text: String) {
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification(text))
    }

    override fun onDestroy() {
        (getSystemService(Context.LOCATION_SERVICE) as LocationManager).removeUpdates(this)
        scope.cancel()
        _running.value = false
        super.onDestroy()
    }

    @Deprecated("Deprecated in Java")
    override fun onStatusChanged(provider: String?, status: Int, extras: android.os.Bundle?) = Unit
    override fun onProviderEnabled(provider: String) = Unit
    override fun onProviderDisabled(provider: String) = Unit

    companion object {
        private const val CHANNEL = "trip"
        private const val NOTIFICATION_ID = 42
        private const val INTERVAL_MS = 120_000L
        private const val MAX_QUEUE = 720 // a full day of fixes at 2-minute spacing
        const val ACTION_STOP = "io.ascend.app.trip.STOP"
        private val _running = MutableStateFlow(false)
        val running: StateFlow<Boolean> = _running.asStateFlow()
        private val _status = MutableStateFlow<JSONObject?>(null)
        val status: StateFlow<JSONObject?> = _status.asStateFlow()

        fun start(context: Context) {
            context.startForegroundService(Intent(context, TripTrackingService::class.java))
        }

        fun stop(context: Context) {
            context.startService(Intent(context, TripTrackingService::class.java).setAction(ACTION_STOP))
        }
    }
}
