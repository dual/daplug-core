from __future__ import annotations

from typing import Any, Dict, Optional, Tuple, Union

import boto3
import simplejson as json

from . import logger


class PublishError(Exception):
    """Raised by ``publish(raise_on_error=True)`` when publishing the message fails."""

    def __init__(self, event: Optional[str], arn: str, cause: Union[Exception, str]):
        self.event = event
        self.arn = arn
        self.cause_message = str(cause)
        super().__init__(f"publish_sns_error: event={event} arn={arn}: {cause}")

    def __reduce__(self) -> Tuple[Any, ...]:
        return (self.__class__, (self.event, self.arn, self.cause_message))


def _event_name(attributes: Any) -> Optional[str]:
    event = attributes.get("event") if isinstance(attributes, dict) else None
    return event.get("StringValue") if isinstance(event, dict) else None


def publish(**kwargs: Any) -> None:
    if not kwargs.get("arn") or not kwargs.get("data"):
        return
    try:
        sns_client = boto3.client(
            "sns", region_name=kwargs.get("region"), endpoint_url=kwargs.get("endpoint")
        )
        publish_kwargs: Dict[str, Any] = {
            "TopicArn": kwargs["arn"],
            "Message": json.dumps(kwargs["data"]),
            "MessageAttributes": kwargs.get("attributes", {}),
        }
        if kwargs.get("fifo_group_id"):
            publish_kwargs["MessageGroupId"] = kwargs["fifo_group_id"]
        if kwargs.get("fifo_duplication_id"):
            publish_kwargs["MessageDeduplicationId"] = kwargs["fifo_duplication_id"]
        sns_client.publish(**publish_kwargs)
    except Exception as exc:  # pylint: disable=broad-except
        event = _event_name(kwargs.get("attributes"))
        if kwargs.get("raise_on_error") is True:
            raise PublishError(event, kwargs["arn"], exc) from exc
        logger.log(
            level="WARN",
            log={"error": f"publish_sns_error: {exc}", "event": event, "arn": kwargs["arn"]},
        )
