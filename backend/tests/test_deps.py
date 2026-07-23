"""Unit test for AppState's one-run-at-a-time guard. Exercised directly
rather than through the HTTP layer: FastAPI's synchronous TestClient runs a
request's BackgroundTasks to completion before the call returns, so it can't
observe two requests genuinely overlapping in time — this is the level
where the actual race-safety lives.
"""
from app.config import Settings
from app.deps import AppState


def test_try_start_rejects_a_second_run_while_one_is_active(tmp_path):
    settings = Settings(state_dir=tmp_path / "var")
    state = AppState(settings)
    try:
        first = state.try_start("run-1")
        assert first is not None
        assert state.active_run_id == "run-1"

        second = state.try_start("run-2")
        assert second is None
        assert state.active_run_id == "run-1"  # unchanged

        state.finish("run-1")
        assert state.active_run_id is None

        third = state.try_start("run-2")
        assert third is not None
        assert state.active_run_id == "run-2"
    finally:
        state.close()
