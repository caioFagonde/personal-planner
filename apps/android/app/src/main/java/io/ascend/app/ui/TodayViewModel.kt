package io.ascend.app.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.ascend.app.data.AscendApiClient
import io.ascend.app.data.WorkspaceSnapshot
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class TodayViewModel(
    private val apiClient: AscendApiClient = AscendApiClient()
) : ViewModel() {
    private val _uiState = MutableStateFlow<TodayUiState>(TodayUiState.Loading)
    val uiState: StateFlow<TodayUiState> = _uiState.asStateFlow()

    init { refresh() }

    fun refresh() {
        viewModelScope.launch(Dispatchers.IO) {
            _uiState.value = TodayUiState.Loading
            _uiState.value = try {
                TodayUiState.Success(apiClient.fetchWorkspace())
            } catch (e: Exception) {
                TodayUiState.Error(e.message ?: e::class.java.simpleName)
            }
        }
    }
}

sealed interface TodayUiState {
    data object Loading : TodayUiState
    data class Success(val snapshot: WorkspaceSnapshot) : TodayUiState
    data class Error(val message: String) : TodayUiState
}
