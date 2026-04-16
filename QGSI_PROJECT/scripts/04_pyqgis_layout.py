"""
Script 4 — PyQGIS Print Layout
Run inside the QGIS Python Console (Plugins > Python Console > Run Script).

Loads:
  - LST raster          (data/processed/lst_celsius.tif)
  - NDVI raster         (data/processed/ndvi.tif)
  - Census tracts GeoJSON (data/processed/vulnerability.geojson)
  - Parks shapefile     (data/raw/parks/cook_county_parks.gpkg)

Applies pseudo-color ramps, builds an A4 landscape print layout with
title + legend, exports to PDF and PNG.

Set PROJECT_ROOT below if running from a different working directory.
"""

import os
from pathlib import Path

from qgis.core import (
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsStyle,
    QgsColorRampShader,
    QgsRasterShader,
    QgsSingleBandPseudoColorRenderer,
    QgsGraduatedSymbolRenderer,
    QgsRendererRange,
    QgsSymbol,
    QgsClassificationQuantile,
    QgsPrintLayout,
    QgsLayoutItemMap,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutSize,
    QgsLayoutPoint,
    QgsUnitTypes,
    QgsRectangle,
    QgsLayoutExporter,
    QgsLayerTreeLayer,
    QgsLayerTree,
)
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtCore import QRectF

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# Resolve root relative to this script file, or set manually:
PROJECT_ROOT = Path(__file__).resolve().parent.parent

LST_PATH     = str(PROJECT_ROOT / "data" / "processed" / "lst_celsius.tif")
NDVI_PATH    = str(PROJECT_ROOT / "data" / "processed" / "ndvi.tif")
TRACTS_PATH  = str(PROJECT_ROOT / "data" / "processed" / "vulnerability.geojson")
PARKS_PATH   = str(PROJECT_ROOT / "data" / "raw"       / "parks" / "cook_county_parks.gpkg")

OUT_PDF = str(PROJECT_ROOT / "outputs" / "maps" / "cook_county_heat_vulnerability.pdf")
OUT_PNG = str(PROJECT_ROOT / "outputs" / "maps" / "cook_county_heat_vulnerability.png")

os.makedirs(str(PROJECT_ROOT / "outputs" / "maps"), exist_ok=True)

# ---------------------------------------------------------------------------
# Helper: build a pseudo-color renderer from a named color ramp
# ---------------------------------------------------------------------------

def pseudocolor_renderer(layer: QgsRasterLayer, color_ramp_name: str,
                          n_classes: int = 10,
                          mode=QgsColorRampShader.Type.Interpolated) -> None:
    """Apply a pseudo-color ramp to a single-band raster layer."""
    provider = layer.dataProvider()
    band      = 1
    stats     = provider.bandStatistics(band)
    min_val   = stats.minimumValue
    max_val   = stats.maximumValue

    ramp = QgsStyle.defaultStyle().colorRamp(color_ramp_name)
    if ramp is None:
        raise ValueError(f"Color ramp '{color_ramp_name}' not found in QGIS styles.")

    color_ramp_shader = QgsColorRampShader(min_val, max_val, ramp, mode)
    color_ramp_shader.classifyColorRamp(classes=n_classes)

    raster_shader = QgsRasterShader()
    raster_shader.setRasterShaderFunction(color_ramp_shader)

    renderer = QgsSingleBandPseudoColorRenderer(provider, band, raster_shader)
    layer.setRenderer(renderer)
    layer.triggerRepaint()


# ---------------------------------------------------------------------------
# Helper: graduated renderer for a vector field
# ---------------------------------------------------------------------------

def graduated_renderer(layer: QgsVectorLayer, field: str,
                        color_ramp_name: str, n_classes: int = 5) -> None:
    """Apply a graduated (quantile) classification to a vector layer field."""
    renderer = QgsGraduatedSymbolRenderer(field)
    renderer.setClassificationMethod(QgsClassificationQuantile())
    renderer.updateClasses(layer, n_classes)

    ramp = QgsStyle.defaultStyle().colorRamp(color_ramp_name)
    if ramp is None:
        raise ValueError(f"Color ramp '{color_ramp_name}' not found.")
    renderer.updateColorRamp(ramp)
    layer.setRenderer(renderer)
    layer.triggerRepaint()


# ---------------------------------------------------------------------------
# Load layers
# ---------------------------------------------------------------------------

def load_layers():
    print("Loading layers …")
    lst_layer    = QgsRasterLayer(LST_PATH,    "LST (°C)")
    ndvi_layer   = QgsRasterLayer(NDVI_PATH,   "NDVI")
    tracts_layer = QgsVectorLayer(TRACTS_PATH, "Vulnerability (tracts)", "ogr")
    parks_layer  = QgsVectorLayer(PARKS_PATH,  "Parks", "ogr")

    for lyr in [lst_layer, ndvi_layer, tracts_layer, parks_layer]:
        if not lyr.isValid():
            raise RuntimeError(f"Layer failed to load: {lyr.name()} — check path.")
        QgsProject.instance().addMapLayer(lyr)
        print(f"  Loaded: {lyr.name()}")

    return lst_layer, ndvi_layer, tracts_layer, parks_layer


# ---------------------------------------------------------------------------
# Apply symbology
# ---------------------------------------------------------------------------

def apply_symbology(lst_layer, ndvi_layer, tracts_layer, parks_layer):
    print("Applying symbology …")

    # LST — RdYlBu reversed (red = hot, blue = cool)
    pseudocolor_renderer(lst_layer,  "RdYlBu")

    # NDVI — Greens (dark = high vegetation)
    pseudocolor_renderer(ndvi_layer, "Greens")

    # Vulnerability score — RdYlGn reversed (red = high vulnerability)
    if "vulnerability_score" in [f.name() for f in tracts_layer.fields()]:
        graduated_renderer(tracts_layer, "vulnerability_score", "RdYlGn", n_classes=5)

    # Parks — simple dark green fill
    parks_sym = QgsSymbol.defaultSymbol(parks_layer.geometryType())
    parks_sym.setColor(QColor("#1a6b1a"))
    parks_sym.setOpacity(0.7)
    parks_layer.renderer().setSymbol(parks_sym)
    parks_layer.triggerRepaint()

    print("  Symbology applied.")


# ---------------------------------------------------------------------------
# Build print layout
# ---------------------------------------------------------------------------

def build_layout(lst_layer, ndvi_layer, tracts_layer, parks_layer):
    print("Building print layout …")

    project = QgsProject.instance()
    manager = project.layoutManager()

    # Remove any existing layout with the same name
    existing = manager.layoutByName("Cook County Heat Vulnerability")
    if existing:
        manager.removeLayout(existing)

    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("Cook County Heat Vulnerability")

    # A4 landscape: 297 × 210 mm
    pc = layout.pageCollection()
    pc.pages()[0].setPageSize(
        QgsLayoutSize(297, 210, QgsUnitTypes.LayoutUnit.LayoutMillimeters)
    )

    # ---- Map frame -------------------------------------------------------
    map_item = QgsLayoutItemMap(layout)
    map_item.setRect(QRectF(0, 0, 10, 10))          # placeholder, resized below
    layout.addLayoutItem(map_item)

    map_item.attemptSetSceneRect(QRectF(10, 20, 200, 175))   # x,y,w,h in mm

    # Set extent to the tracts layer bounding box
    extent = tracts_layer.extent()
    map_item.setExtent(extent)

    # Layer order in map: parks (bottom), tracts, NDVI, LST (top)
    map_item.setLayers([lst_layer, ndvi_layer, tracts_layer, parks_layer])
    map_item.setKeepLayerSet(True)

    # ---- Title label -----------------------------------------------------
    title = QgsLayoutItemLabel(layout)
    layout.addLayoutItem(title)
    title.setText("Cook County Urban Heat Vulnerability")
    font = QFont("Arial", 14, QFont.Weight.Bold)
    title.setFont(font)
    title.attemptSetSceneRect(QRectF(10, 5, 200, 12))

    # ---- Legend ----------------------------------------------------------
    legend = QgsLayoutItemLegend(layout)
    layout.addLayoutItem(legend)
    legend.setTitle("Legend")
    legend.setLinkedMap(map_item)

    # Build legend with only these layers
    root = QgsLayerTree()
    for lyr in [lst_layer, ndvi_layer, tracts_layer, parks_layer]:
        root.addLayer(lyr)
    legend.model().setRootGroup(root)

    legend.attemptSetSceneRect(QRectF(218, 20, 72, 120))

    manager.addLayout(layout)
    print("  Layout built.")
    return layout


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def export_layout(layout):
    print(f"Exporting …")
    exporter = QgsLayoutExporter(layout)

    # PDF
    pdf_settings = QgsLayoutExporter.PdfExportSettings()
    result = exporter.exportToPdf(OUT_PDF, pdf_settings)
    if result == QgsLayoutExporter.ExportResult.Success:
        print(f"  PDF → {OUT_PDF}")
    else:
        print(f"  PDF export failed (code {result})")

    # PNG (300 dpi)
    img_settings = QgsLayoutExporter.ImageExportSettings()
    img_settings.dpi = 300
    result = exporter.exportToImage(OUT_PNG, img_settings)
    if result == QgsLayoutExporter.ExportResult.Success:
        print(f"  PNG → {OUT_PNG}")
    else:
        print(f"  PNG export failed (code {result})")


# ---------------------------------------------------------------------------
# Entry point — called when run in QGIS Python Console
# ---------------------------------------------------------------------------

def main():
    print("=== Step 4: PyQGIS Print Layout ===\n")
    lst_layer, ndvi_layer, tracts_layer, parks_layer = load_layers()
    apply_symbology(lst_layer, ndvi_layer, tracts_layer, parks_layer)
    layout = build_layout(lst_layer, ndvi_layer, tracts_layer, parks_layer)
    export_layout(layout)
    print("\n=== PyQGIS layout export complete ===")


main()
