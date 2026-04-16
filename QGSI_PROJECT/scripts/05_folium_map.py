"""
Script 5 — Folium Interactive Map
Creates an interactive choropleth of vulnerability_score from the GeoJSON,
with tooltip, parks overlay, and high-vulnerability outline layer.
Saves to outputs/maps/index.html.

Input:  data/processed/vulnerability.geojson
        data/raw/parks/cook_county_parks.gpkg
Output: outputs/maps/index.html
"""

import json
import numpy as np
import geopandas as gpd
import folium
from folium import GeoJson, GeoJsonTooltip
from branca.colormap import LinearColormap
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT         = Path(__file__).resolve().parent.parent
VULN_FILE    = ROOT / "data" / "processed" / "vulnerability.geojson"
PARKS_FILE   = ROOT / "data" / "raw" / "parks" / "cook_county_parks.gpkg"
OUTPUT_HTML  = ROOT / "outputs" / "maps" / "index.html"
OUTPUT_HTML.parent.mkdir(parents=True, exist_ok=True)

HIGH_VULN_THRESHOLD = 0.6   # vulnerability_score cutoff for dashed red outline

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------

def load_data():
    print("[1/4] Loading data …")
    tracts = gpd.read_file(VULN_FILE).to_crs("EPSG:4326")
    parks  = gpd.read_file(PARKS_FILE).to_crs("EPSG:4326")
    print(f"  Tracts: {len(tracts)}  |  Parks: {len(parks)}")
    return tracts, parks

# ---------------------------------------------------------------------------
# Build map
# ---------------------------------------------------------------------------

def build_map(tracts: gpd.GeoDataFrame, parks: gpd.GeoDataFrame) -> folium.Map:
    print("[2/4] Building Folium map …")

    # Map centred on Cook County
    center = [tracts.geometry.centroid.y.mean(), tracts.geometry.centroid.x.mean()]
    m = folium.Map(location=center, zoom_start=10, tiles="CartoDB positron")

    # ------------------------------------------------------------------
    # Color map: green (low) → yellow → red (high vulnerability)
    # ------------------------------------------------------------------
    scores = tracts["vulnerability_score"].dropna()
    colormap = LinearColormap(
        colors=["#1a9641", "#ffffbf", "#d7191c"],
        vmin=float(scores.min()),
        vmax=float(scores.max()),
        caption="Vulnerability Score (0 = low, 1 = high)",
    )
    colormap.add_to(m)

    # ------------------------------------------------------------------
    # Tooltip fields — only include columns that exist in the GeoJSON
    # ------------------------------------------------------------------
    desired_tooltip_fields = [
        "GEOID", "NAME",
        "lst_mean", "ndvi_mean",
        "park_coverage_pct", "park_distance_m",
        "low_income_pct", "minority_pct",
        "vulnerability_score", "vulnerability_quintile",
    ]
    tooltip_fields = [f for f in desired_tooltip_fields if f in tracts.columns]

    tooltip_aliases = {
        "GEOID":                  "Tract GEOID:",
        "NAME":                   "Tract Name:",
        "lst_mean":               "Mean LST (°C):",
        "ndvi_mean":              "Mean NDVI:",
        "park_coverage_pct":      "Park Coverage (%):",
        "park_distance_m":        "Dist. to Park (m):",
        "low_income_pct":         "Low Income (%):",
        "minority_pct":           "Minority (%):",
        "vulnerability_score":    "Vulnerability Score:",
        "vulnerability_quintile": "Quintile (1–5):",
    }
    aliases = [tooltip_aliases.get(f, f + ":") for f in tooltip_fields]

    # ------------------------------------------------------------------
    # Choropleth layer — tracts coloured by vulnerability_score
    # ------------------------------------------------------------------
    tracts_json = json.loads(tracts.to_json())

    def style_tract(feature):
        score = feature["properties"].get("vulnerability_score")
        if score is None or (isinstance(score, float) and np.isnan(score)):
            fill = "#cccccc"
        else:
            fill = colormap(score)
        return {
            "fillColor": fill,
            "fillOpacity": 0.70,
            "color": "#555555",
            "weight": 0.4,
        }

    GeoJson(
        tracts_json,
        name="Vulnerability Score",
        style_function=style_tract,
        tooltip=GeoJsonTooltip(
            fields=tooltip_fields,
            aliases=aliases,
            localize=True,
            sticky=False,
            labels=True,
            style=(
                "background-color: white; color: #333333; "
                "font-family: Arial; font-size: 12px; padding: 6px;"
            ),
        ),
    ).add_to(m)

    # ------------------------------------------------------------------
    # Parks layer — dark green fill
    # ------------------------------------------------------------------
    print("  Adding parks layer …")
    parks_json = json.loads(parks.to_json())

    GeoJson(
        parks_json,
        name="Parks (OSM)",
        style_function=lambda _: {
            "fillColor": "#1a6b1a",
            "fillOpacity": 0.55,
            "color": "#0d3d0d",
            "weight": 0.8,
        },
        tooltip=GeoJsonTooltip(fields=["name"], aliases=["Park:"])
        if "name" in parks.columns else None,
    ).add_to(m)

    # ------------------------------------------------------------------
    # High-vulnerability outline — dashed red border
    # ------------------------------------------------------------------
    print(f"  Adding high-vulnerability outline (score ≥ {HIGH_VULN_THRESHOLD}) …")
    high_vuln = tracts[tracts["vulnerability_score"] >= HIGH_VULN_THRESHOLD].copy()
    if not high_vuln.empty:
        high_json = json.loads(high_vuln.to_json())
        GeoJson(
            high_json,
            name=f"High Vulnerability (≥ {HIGH_VULN_THRESHOLD})",
            style_function=lambda _: {
                "fillColor": "none",
                "fillOpacity": 0,
                "color": "#cc0000",
                "weight": 2.5,
                "dashArray": "6 4",
            },
        ).add_to(m)
        print(f"    {len(high_vuln)} high-vulnerability tracts outlined.")
    else:
        print(f"    No tracts above threshold {HIGH_VULN_THRESHOLD}.")

    # ------------------------------------------------------------------
    # Layer control
    # ------------------------------------------------------------------
    folium.LayerControl(collapsed=False).add_to(m)
    return m

# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------

def save_map(m: folium.Map) -> None:
    print(f"[3/4] Saving map …")
    m.save(str(OUTPUT_HTML))
    print(f"  Saved → {OUTPUT_HTML}")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=== Step 5a: Folium Interactive Map ===\n")
    tracts, parks = load_data()
    m = build_map(tracts, parks)
    save_map(m)
    print(f"\nOpen in browser: {OUTPUT_HTML}")
    print("\n=== Folium map complete ===")
