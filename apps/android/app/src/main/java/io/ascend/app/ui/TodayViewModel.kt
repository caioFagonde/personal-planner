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
import java.time.LocalDate

class TodayViewModel(
    private val apiClient: AscendApiClient = AscendApiClient()
) : ViewModel() {
    private val _uiState = MutableStateFlow<TodayUiState>(TodayUiState.Loading)
    val uiState: StateFlow<TodayUiState> = _uiState.asStateFlow()

    var locationProvider: (() -> Pair<Double, Double>?)? = null

    private val _day = MutableStateFlow(LocalDate.now())
    val day: StateFlow<LocalDate> = _day.asStateFlow()

    init { refresh() }

    fun refresh() {
        viewModelScope.launch(Dispatchers.IO) {
            _uiState.value = TodayUiState.Loading
            locationProvider?.invoke()?.let { (lat, lon) ->
                runCatching { apiClient.reportLocation(lat, lon) }
            }
            _uiState.value = try {
                TodayUiState.Success(apiClient.fetchWorkspace(_day.value.toString()))
            } catch (e: Exception) {
                TodayUiState.Error(e.message ?: e::class.java.simpleName)
            }
        }
    }

    fun shiftDay(days: Long) {
        _day.value = _day.value.plusDays(days)
        refreshSessions()
    }

    fun markSession(id: String, status: String) {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                apiClient.setSessionStatus(id, status)
            } catch (e: Exception) {
                _uiState.value = TodayUiState.Error(e.message ?: e::class.java.simpleName)
                return@launch
            }
            refreshSessions()
        }
    }

    private fun refreshSessions() {
        viewModelScope.launch(Dispatchers.IO) {
            val current = _uiState.value as? TodayUiState.Success ?: return@launch refresh()
            _uiState.value = try {
                TodayUiState.Success(current.snapshot.copy(sessions = apiClient.fetchAgenda(_day.value.toString())))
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
