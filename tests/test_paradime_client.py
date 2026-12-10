import sys
from types import ModuleType, SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest
from pydantic import ValidationError

from dbt_loom.clients.paradime import (
    ParadimeClient,
    ParadimeReferenceConfig,
    ParadimeSlugNotSupportedError,
)
from dbt_loom.config import ManifestReference, ManifestReferenceType
from dbt_loom.manifests import ManifestLoader

CREDENTIALS = {
    "api_key": "key",
    "api_secret": "secret",
    "api_endpoint": "https://example.invalid/graphql",
}


@pytest.fixture
def fake_paradime(monkeypatch):
    """Install a fake `paradime` module that records manifest requests."""

    calls: List[Dict[str, Any]] = []

    def build(supports_slug: bool) -> List[Dict[str, Any]]:
        if supports_slug:

            def get_latest_manifest_json(
                schedule_name: Optional[str] = None,
                command_index: Optional[int] = None,
                max_runs: int = 50,
                *,
                slug: Optional[str] = None,
            ) -> Dict:
                calls.append(
                    {
                        "schedule_name": schedule_name,
                        "slug": slug,
                        "command_index": command_index,
                    }
                )
                return {"nodes": {}}

        else:

            def get_latest_manifest_json(  # type: ignore[misc]
                schedule_name: str,
                command_index: Optional[int] = None,
                max_runs: int = 50,
            ) -> Dict:
                calls.append(
                    {"schedule_name": schedule_name, "command_index": command_index}
                )
                return {"nodes": {}}

        class Paradime:
            def __init__(self, api_key: str, api_secret: str, api_endpoint: str):
                self.bolt = SimpleNamespace(
                    get_latest_manifest_json=get_latest_manifest_json
                )

        module = ModuleType("paradime")
        module.Paradime = Paradime  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "paradime", module)
        return calls

    return build


def test_config_accepts_schedule_name_only():
    config = ParadimeReferenceConfig(schedule_name="my_schedule")

    assert config.schedule_name == "my_schedule"
    assert config.schedule_slug is None


def test_config_accepts_schedule_slug_only():
    config = ParadimeReferenceConfig(schedule_slug="my-schedule")

    assert config.schedule_slug == "my-schedule"
    assert config.schedule_name is None


def test_config_requires_a_schedule_identifier():
    with pytest.raises(ValidationError, match="Exactly one of"):
        ParadimeReferenceConfig()


def test_config_rejects_both_schedule_identifiers():
    with pytest.raises(ValidationError, match="Exactly one of"):
        ParadimeReferenceConfig(
            schedule_name="my_schedule", schedule_slug="my-schedule"
        )


def test_manifest_reference_resolves_paradime_slug_config():
    reference = ManifestReference(
        name="paradime_project",
        type=ManifestReferenceType.paradime,
        config={"schedule_slug": "my-schedule", **CREDENTIALS},
    )

    assert isinstance(reference.config, ParadimeReferenceConfig)
    assert reference.config.schedule_slug == "my-schedule"


def test_client_requires_a_schedule_identifier():
    with pytest.raises(ValueError, match="Exactly one of"):
        ParadimeClient(**CREDENTIALS)


def test_client_fetches_by_schedule_name(fake_paradime):
    calls = fake_paradime(supports_slug=True)

    manifest = ParadimeClient(
        schedule_name="my_schedule", command_index=2, **CREDENTIALS
    ).load_manifest()

    assert manifest == {"nodes": {}}
    assert calls == [{"schedule_name": "my_schedule", "slug": None, "command_index": 2}]


def test_client_fetches_by_schedule_name_with_older_sdk(fake_paradime):
    calls = fake_paradime(supports_slug=False)

    ParadimeClient(schedule_name="my_schedule", **CREDENTIALS).load_manifest()

    assert calls == [{"schedule_name": "my_schedule", "command_index": None}]


def test_client_fetches_by_schedule_slug(fake_paradime):
    calls = fake_paradime(supports_slug=True)

    ParadimeClient(schedule_slug="my-schedule", **CREDENTIALS).load_manifest()

    assert calls == [
        {"schedule_name": None, "slug": "my-schedule", "command_index": None}
    ]


def test_client_slug_fails_clearly_with_older_sdk(fake_paradime):
    calls = fake_paradime(supports_slug=False)

    with pytest.raises(
        ParadimeSlugNotSupportedError, match="cannot fetch a schedule by slug"
    ):
        ParadimeClient(schedule_slug="my-schedule", **CREDENTIALS).load_manifest()

    assert calls == []


def test_manifest_loader_passes_slug_to_paradime(fake_paradime):
    calls = fake_paradime(supports_slug=True)

    config = ParadimeReferenceConfig(schedule_slug="my-schedule", **CREDENTIALS)
    output = ManifestLoader.load_from_paradime(config)

    assert output == {"nodes": {}}
    assert calls == [
        {"schedule_name": None, "slug": "my-schedule", "command_index": None}
    ]
