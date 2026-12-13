# 0011. Gaia DR4 access

Date: 2026-12-13. Status: **checked; DR4 is reachable.** Run: `uv run python scripts/check_gaia_dr4.py` (report in `data/spike/gaia-dr4-check.json`, git-ignored).

- The ESA TAP service (`https://gea.esac.esa.int/tap-server/tap/sync`) lists `gaiadr1` to `gaiadr4`. `gaiadr4` has 120 tables.
- `gaiadr4.gaia_source` has 123 columns, including every one the plan needs: `source_id`, `ra`, `dec`, `parallax`, `pmra`, `pmdec`, `phot_g_mean_mag`, `phot_bp_mean_mag`, `phot_rp_mean_mag`, `phot_variable_flag`.
- The tables the plan named are there: `all_source_astrometry`, `all_source_photometry`, `all_source_flags` (plan 3.5). Epoch photometry is `all_source_photometry`; spectro-photometric epochs are `ap_xp_epoch` and `ap_rvs_epoch`.
- Cone searches of 0.25 degrees answer at the three tile centres: 186 sources with G under 16 near M44's, 103 near T CrB's, 795 near Tabby's.
- No key is needed.

## What follows

DR4 replaces DR3 as the source for packet block 6 (the modern era) and for the vanished protocol's second step (absence from Gaia, plan 6.6). DR3 stays as the fallback behind the same tool. The `catalogs` MCP server gets `gaia_source` and `gaia_timeseries` when block 6 is built; nothing is pulled yet.
