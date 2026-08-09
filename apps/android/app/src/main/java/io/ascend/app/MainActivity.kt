package io.ascend.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import io.ascend.app.ui.TodayScreen
import io.ascend.app.ui.TodayViewModel
import io.ascend.app.ui.theme.AscendTheme

class MainActivity : ComponentActivity() {
    private val viewModel: TodayViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            AscendTheme {
                TodayScreen(viewModel = viewModel)
            }
        }
    }
}
