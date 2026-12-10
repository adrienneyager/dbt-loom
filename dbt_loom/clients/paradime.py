import inspect
import os
from typing import Dict, Optional

from pydantic import BaseModel, model_validator

from dbt_loom.logging import fire_event


class ParadimeSlugNotSupportedError(Exception):
    """Error raised when a schedule slug is configured but the installed
    paradime-io cannot fetch a schedule by slug."""


def _validate_schedule_identifier(
    schedule_name: Optional[str], schedule_slug: Optional[str]
) -> None:
    """Require exactly one of a schedule name or a schedule slug."""

    if bool(schedule_name) == bool(schedule_slug):
        raise ValueError(
            "Exactly one of `schedule_name` or `schedule_slug` must be provided "
            "for a Paradime manifest."
        )


class ParadimeReferenceConfig(BaseModel):
    """Configuration for a Paradime reference."""

    schedule_name: Optional[str] = None
    schedule_slug: Optional[str] = None
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    api_endpoint: Optional[str] = None
    command_index: Optional[int] = None

    @model_validator(mode="after")
    def validate_schedule_identifier(self) -> "ParadimeReferenceConfig":
        """Require exactly one of `schedule_name` or `schedule_slug`."""

        _validate_schedule_identifier(self.schedule_name, self.schedule_slug)
        return self


class ParadimeClient:
    """
    API Client for Paradime. Fetches latest manifest for a given Bolt schedule.
    """

    api_key: str
    api_secret: str
    api_endpoint: str
    schedule_name: Optional[str]
    schedule_slug: Optional[str]
    command_index: Optional[int]

    def __init__(
        self,
        schedule_name: Optional[str] = None,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        api_endpoint: Optional[str] = None,
        command_index: Optional[int] = None,
        schedule_slug: Optional[str] = None,
    ) -> None:
        api_key_resolved = api_key or os.environ.get("PARADIME_API_KEY")
        api_secret_resolved = api_secret or os.environ.get("PARADIME_API_SECRET")
        api_endpoint_resolved = api_endpoint or os.environ.get("PARADIME_API_ENDPOINT")

        if not (api_key_resolved and api_secret_resolved and api_endpoint_resolved):
            raise Exception(
                "A Paradime API key, secret, and endpoint must be provided to dbt-loom when fetching manifest "
                "data from Paradime. Please provide them via the `PARADIME_API_KEY`, `PARADIME_API_SECRET`, and "
                "`PARADIME_API_ENDPOINT` environment variables, or via the dbt-loom config yml file. "
            )

        _validate_schedule_identifier(schedule_name, schedule_slug)

        self.api_key = api_key_resolved
        self.api_secret = api_secret_resolved
        self.api_endpoint = api_endpoint_resolved
        self.schedule_name = schedule_name
        self.schedule_slug = schedule_slug
        self.command_index = command_index

    def load_manifest(self) -> Dict:
        """Load the manifest.json for the latest run of the schedule."""

        try:
            from paradime import Paradime
        except ImportError:
            fire_event(msg="dbt-loom expected paradime-io to be installed.")
            raise

        paradime_client = Paradime(
            api_key=self.api_key,
            api_secret=self.api_secret,
            api_endpoint=self.api_endpoint,
        )

        get_latest_manifest_json = paradime_client.bolt.get_latest_manifest_json

        if self.schedule_slug:
            # Older paradime-io releases can only look up a schedule by name.
            if "slug" not in inspect.signature(get_latest_manifest_json).parameters:
                raise ParadimeSlugNotSupportedError(
                    "The installed version of paradime-io cannot fetch a schedule by "
                    "slug. Please upgrade paradime-io, or configure `schedule_name` "
                    "instead of `schedule_slug`."
                )

            return get_latest_manifest_json(
                slug=self.schedule_slug,
                command_index=self.command_index,
            )

        return get_latest_manifest_json(
            schedule_name=self.schedule_name,
            command_index=self.command_index,
        )
