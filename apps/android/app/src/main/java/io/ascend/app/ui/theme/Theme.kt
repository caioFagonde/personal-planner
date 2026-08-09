package io.ascend.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val VoidBg = Color(0xFF050907)
val SurfaceBg = Color(0xFF0A140C)
val SurfaceRaised = Color(0xFF102016)
val PhosphorGreen = Color(0xFF5DFF86)
val PhosphorSoft = Color(0xFF35BF61)
val MutedGreen = Color(0xFF5F8D68)
val Amber = Color(0xFFFFD166)
val CriticalRed = Color(0xFFFF5D73)

private val AscendColorScheme = darkColorScheme(
    primary = PhosphorGreen,
    onPrimary = VoidBg,
    secondary = MutedGreen,
    onSecondary = PhosphorGreen,
    background = VoidBg,
    onBackground = PhosphorGreen,
    surface = SurfaceBg,
    onSurface = PhosphorGreen,
    surfaceVariant = SurfaceRaised,
    onSurfaceVariant = MutedGreen
)

@Composable
fun AscendTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = AscendColorScheme,
        content = content
    )
}
