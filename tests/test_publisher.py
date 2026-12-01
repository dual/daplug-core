import json
from types import SimpleNamespace

import pytest

from daplug_core import publisher
from tests.mocks.fakes import FakeSNSClient, RecordingLogger


def test_publish_sends_message(monkeypatch):
    sns_client = FakeSNSClient()
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))
    logger = RecordingLogger()
    monkeypatch.setattr(publisher, "logger", logger)

    publisher.publish(
        arn="arn:topic",
        data={"id": 123},
        attributes={"extra": "value"},
        fifo_group_id="group",
        fifo_duplication_id="dup",
        region="us-east-1",
        endpoint="https://sns.test",
    )

    assert len(sns_client.published) == 1
    payload = sns_client.published[0]
    assert payload["TopicArn"] == "arn:topic"
    assert json.loads(payload["Message"]) == {"id": 123}
    assert payload["MessageAttributes"] == {"extra": "value"}
    assert payload["MessageGroupId"] == "group"
    assert payload["MessageDeduplicationId"] == "dup"
    assert logger.entries == []


def test_publish_returns_early_without_required_args(monkeypatch):
    called = {"count": 0}

    def _client(*_, **__):
        called["count"] += 1
        raise AssertionError("client should not be invoked")

    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=_client))

    publisher.publish(data={"id": 1})

    assert called["count"] == 0


def test_publish_logs_when_client_raises(monkeypatch):
    sns_client = FakeSNSClient(should_raise=True)
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))
    logger = RecordingLogger()
    monkeypatch.setattr(publisher, "logger", logger)

    publisher.publish(arn="arn:topic", data={"id": 1})

    assert len(logger.entries) == 1
    log_entry = logger.entries[0]
    assert log_entry["level"] == "WARN"
    assert "publish_sns_error" in log_entry["log"]["error"]


def test_publish_warn_includes_event_name(monkeypatch):
    sns_client = FakeSNSClient(should_raise=True)
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))
    logger = RecordingLogger()
    monkeypatch.setattr(publisher, "logger", logger)

    result = publisher.publish(
        arn="arn:topic",
        data={"id": 1},
        attributes={"event": {"DataType": "String", "StringValue": "v1-thing-created"}},
    )

    assert result is None
    assert logger.entries == [
        {
            "level": "WARN",
            "log": {
                "error": "publish_sns_error: publish boom",
                "event": "v1-thing-created",
                "arn": "arn:topic",
            },
        }
    ]


def test_publish_raise_on_error_raises_publish_error(monkeypatch):
    sns_client = FakeSNSClient(should_raise=True)
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))
    logger = RecordingLogger()
    monkeypatch.setattr(publisher, "logger", logger)

    with pytest.raises(publisher.PublishError) as exc_info:
        publisher.publish(
            arn="arn:topic",
            data={"id": 1},
            attributes={"event": {"DataType": "String", "StringValue": "v1-thing-created"}},
            raise_on_error=True,
        )

    error = exc_info.value
    assert error.event == "v1-thing-created"
    assert error.arn == "arn:topic"
    assert isinstance(error.__cause__, ValueError)
    assert str(error) == "publish_sns_error: event=v1-thing-created arn=arn:topic: publish boom"
    # The caller owns logging once it opts in, so daplug does not also log.
    assert logger.entries == []


def test_publish_raise_on_error_without_event_attribute(monkeypatch):
    sns_client = FakeSNSClient(should_raise=True)
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))

    with pytest.raises(publisher.PublishError) as exc_info:
        publisher.publish(arn="arn:topic", data={"id": 1}, raise_on_error=True)

    assert exc_info.value.event is None


def test_publish_raise_on_error_success_does_not_raise(monkeypatch):
    sns_client = FakeSNSClient()
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))

    publisher.publish(arn="arn:topic", data={"id": 1}, raise_on_error=True)

    assert len(sns_client.published) == 1


def test_publish_raise_on_error_still_skips_without_arn(monkeypatch):
    def _client(*_, **__):
        raise AssertionError("client should not be invoked")

    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=_client))

    assert publisher.publish(data={"id": 1}, raise_on_error=True) is None


def test_publish_raise_on_error_requires_real_true(monkeypatch):
    sns_client = FakeSNSClient(should_raise=True)
    monkeypatch.setattr(publisher, "boto3", SimpleNamespace(client=lambda *_, **__: sns_client))
    logger = RecordingLogger()
    monkeypatch.setattr(publisher, "logger", logger)

    publisher.publish(arn="arn:topic", data={"id": 1}, raise_on_error="false")

    assert logger.entries[0]["level"] == "WARN"


def test_publish_error_survives_pickle():
    import pickle

    error = publisher.PublishError("v1-thing-created", "arn:topic", ValueError("boom"))

    restored = pickle.loads(pickle.dumps(error))

    assert (restored.event, restored.arn, str(restored)) == (error.event, error.arn, str(error))
