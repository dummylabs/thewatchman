"""Tests for stale missing-item cache entries and scan/rescan ordering."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.watchman.const import (
    COORD_DATA_ENTITY_ATTRS,
    COORD_DATA_MISSING_ACTIONS,
    COORD_DATA_MISSING_ENTITIES,
    DOMAIN,
)
from custom_components.watchman.utils.parser_core import ParseResult
from tests import async_init_integration


@pytest.mark.asyncio
async def test_partial_update_prunes_removed_items_from_missing_cache(hass):
    """Stale missing cache entries must be dropped when the parse result no longer has them."""
    config_entry = await async_init_integration(hass)
    try:
        coordinator = hass.data[DOMAIN][config_entry.entry_id]

        parsed_entities = {
            "sensor.other": {"occurrences": [{"path": "a.yaml", "line": 2}]}
        }
        coordinator._force_full_rescan = False
        coordinator._missing_entities_cache = {
            "sensor.removed": [{"path": "a.yaml", "line": 1}],
            "sensor.other": [{"path": "a.yaml", "line": 2}],
        }
        coordinator._missing_actions_cache = {
            "removed.action": [{"path": "a.yaml", "line": 3}]
        }
        # A dirty entity that is no longer in the parsed list: the partial path
        # skips it and leaves the stale cache entries untouched.
        coordinator._dirty_entities = {"sensor.gone"}

        with patch.object(
            coordinator.hub,
            "async_get_all_items",
            AsyncMock(return_value={"entities": parsed_entities, "services": {}}),
        ):
            data = await coordinator._async_update_data()

        ids = [attr["id"] for attr in data[COORD_DATA_ENTITY_ATTRS]]
        assert "sensor.removed" not in coordinator._missing_entities_cache
        assert "removed.action" not in coordinator._missing_actions_cache
        assert ids == ["sensor.other"]
        assert data[COORD_DATA_MISSING_ENTITIES] == 1
        assert data[COORD_DATA_MISSING_ACTIONS] == 0
    finally:
        await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_full_rescan_flag_set_before_saving_stats(hass):
    """A refresh during async_save_stats must take the full rescan path."""
    config_entry = await async_init_integration(hass)
    try:
        coordinator = hass.data[DOMAIN][config_entry.entry_id]
        coordinator._force_full_rescan = False
        parse_result = ParseResult(
            duration=0.1,
            timestamp="2026-01-01T00:00:00",
            ignored_files_count=0,
            processed_files_count=1,
        )
        seen = {}

        async def fake_save_stats(result):
            seen["flag_during_save"] = coordinator._force_full_rescan

        with (
            patch.object(
                coordinator.hub, "async_parse", AsyncMock(return_value=parse_result)
            ),
            patch.object(coordinator, "async_save_stats", side_effect=fake_save_stats),
            patch.object(coordinator, "async_refresh", AsyncMock()),
            patch.object(coordinator, "async_update_entity_tracking", MagicMock()),
            patch.object(coordinator, "update_status", MagicMock()),
        ):
            await coordinator._execute_parse()

        assert seen.get("flag_during_save") is True
    finally:
        await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()
