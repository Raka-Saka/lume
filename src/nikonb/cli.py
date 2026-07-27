from __future__ import annotations

from pathlib import Path

import click

from .catalog import open_catalog
from .ingest import ingest_folder


@click.group()
def main():
    """Lume — photographer-first replacement for Lightroom. Canon + Nikon RAW."""


@main.command()
@click.argument("source", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option(
    "--catalog",
    "catalog_root",
    type=click.Path(path_type=Path),
    default=None,
    help="Catalog root directory (defaults to SOURCE).",
)
def ingest(source: Path, catalog_root: Path | None):
    """Scan SOURCE for Canon/Nikon RAW files and add them to the catalog."""
    root = catalog_root or source
    ok = err = 0
    for path, result in ingest_folder(root, source):
        if result.startswith("ERROR"):
            click.secho(f"  fail  {path}  {result}", fg="red")
            err += 1
        else:
            click.echo(f"  ok    {path.name}  [{result[:8]}]")
            ok += 1
    click.secho(f"\nDone: {ok} ingested, {err} errors. Catalog at {root / '.nikonb'}", fg="green")


@main.command(name="list")
@click.option(
    "--catalog",
    "catalog_root",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    required=True,
)
@click.option("--limit", type=int, default=50)
def list_assets(catalog_root: Path, limit: int):
    """List assets in the catalog, newest first."""
    with open_catalog(catalog_root) as conn:
        rows = conn.execute(
            "SELECT filename, camera_model, iso, shutter, aperture, focal_length, "
            "datetime_original, rating "
            "FROM assets ORDER BY datetime_original DESC LIMIT ?",
            (limit,),
        ).fetchall()
    if not rows:
        click.echo("(catalog empty)")
        return
    for r in rows:
        dt = r["datetime_original"] or "?"
        cam = r["camera_model"] or "?"
        iso = r["iso"] if r["iso"] is not None else "?"
        sh = r["shutter"] or "?"
        ap = f"{r['aperture']:.1f}" if r["aperture"] is not None else "?"
        fl = f"{r['focal_length']:.0f}" if r["focal_length"] is not None else "?"
        stars = "*" * (r["rating"] or 0)
        click.echo(
            f"  {dt:<20} {r['filename']:<24} {cam:<18} "
            f"ISO{iso!s:<5} {sh:<8} f/{ap:<4} {fl}mm  {stars}"
        )


@main.command()
@click.argument(
    "catalog_root",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    required=False,
)
def ui(catalog_root: Path | None):
    """Launch the Qt browser UI. Optionally pass a catalog root to open on startup."""
    from .ui.app import run

    raise SystemExit(run(catalog_root))


if __name__ == "__main__":
    main()
