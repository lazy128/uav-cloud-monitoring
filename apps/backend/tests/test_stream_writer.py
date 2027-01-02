from unittest.mock import MagicMock

import pytest

from app.adapters.outbound.stream_writer import StreamWriter, STREAM


def test_capacity_refuses_new_row_without_trimming_previous_data():
    redis = MagicMock()
    redis.eval.side_effect = [1, 0]
    w = StreamWriter(MagicMock(), MagicMock(), client=redis, max_queue_size=1)
    sample = dict(timestamp=100, uav_id="U1", lat=10, lon=106, alt=1)
    assert w.enqueue(sample)
    assert not w.enqueue(sample)
    assert w.queue_size == w.dropped_count == 1
    assert redis.eval.call_args.args[2:4] == (STREAM, 1)
    assert not redis.xdel.called


def test_fail_then_retry_same_delivery_before_ack():
    client = MagicMock()
    batch = [("1-0", {"row": "example"})]
    client.xlen.return_value = 1
    client.xautoclaim.return_value = ("0-0", batch, [])
    pipe = client.pipeline.return_value.__enter__.return_value
    pipe.xlen.return_value.execute.return_value = [1, 1, 0]
    metrics = MagicMock()
    w = StreamWriter(MagicMock(), metrics, client=client)
    w._stop_event = MagicMock()
    w._stop_event.wait.side_effect = [False, False, True]
    w._stop_event.is_set.return_value = False
    attempts = []

    def commit(entries):
        assert not pipe.xack.called
        attempts.append(entries)
        if len(attempts) == 1:
            raise ConnectionError()

    w._commit = commit
    w._run()
    assert attempts == [batch, batch]
    metrics.inc_batch_flush_error.assert_called_once()
    pipe.xack.assert_called_once_with(STREAM, "postgres", "1-0")
    pipe.xdel.assert_called_once_with(STREAM, "1-0")
    assert w.queue_size == 0


def test_reject_non_finite_before_queue():
    client = MagicMock()
    w = StreamWriter(MagicMock(), MagicMock(), client=client)
    with pytest.raises(ValueError):
        w.enqueue(dict(uav_id="U1", lat=10, lon=106, alt=float("nan")))
    assert not client.eval.called
