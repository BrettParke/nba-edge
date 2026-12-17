from unittest.mock import Mock, call

import pytest

from nbaedge import db


@pytest.mark.parametrize(
    ("sync_results", "intervals"),
    [([True, False], [300, 300]), ([False, True], [60, 300])],
)
def test_remote_sync_polling_interval(monkeypatch, sync_results, intervals):
    sync = Mock(side_effect=sync_results)
    clock = Mock()
    clock.sleep.side_effect = [None, StopIteration]
    threads = Mock()
    monkeypatch.setattr(db, "sync_remote_db", sync)
    monkeypatch.setattr(db, "time", clock)
    monkeypatch.setattr(db, "threading", threads)

    db.start_remote_sync()

    sync.assert_called_once_with()
    threads.Thread.return_value.start.assert_called_once_with()
    with pytest.raises(StopIteration):
        threads.Thread.call_args.kwargs["target"]()
    assert sync.call_args_list == [call(), call()]
    assert clock.sleep.call_args_list == [call(seconds) for seconds in intervals]
