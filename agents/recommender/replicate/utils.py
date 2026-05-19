import os
import re
import httpx
from pathlib import Path
from urllib.parse import urlparse

from recommender.replicate.models import ReplicateResult  # adjust import


def save_replicate_output(
    result: ReplicateResult,
    output_dir: str,
    filename: str | None = None,
) -> Path:
    """
    Save a ReplicateResult's output to a local file.

    Handles two cases:
    - output_url is set: downloads from the URL
    - output is a replicate.helpers.FileOutput: reads directly from the object

    Args:
        result:     The ReplicateResult to save.
        output_dir: Directory where the file will be written.
        filename:   Optional filename. If None, derived from output_url or model slug.

    Returns:
        Path to the saved file.
    """
    os.makedirs(output_dir, exist_ok=True)

    # --- Determine filename ---
    if filename is None:
        if result.output_url:
            # e.g. "out.png" from the URL path
            url_path = urlparse(result.output_url).path
            filename = Path(url_path).name or _slug_from_model(result.model)
        else:
            filename = _slug_from_model(result.model)

    dest = Path(output_dir) / filename

    # --- Fetch content ---
    if result.output_url:
        _download_url(result.output_url, dest)
    elif hasattr(result.output, "read"):
        # replicate.helpers.FileOutput supports .read()
        dest.write_bytes(result.output.read())
    elif hasattr(result.output, "url"):
        # Some FileOutput objects expose .url
        _download_url(result.output.url, dest)
    else:
        raise ValueError(
            f"Cannot save output: no output_url and output type "
            f"{type(result.output)} is not readable."
        )

    return dest


def _download_url(url: str, dest: Path) -> None:
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        response = client.get(url)
        response.raise_for_status()
        dest.write_bytes(response.content)


def _slug_from_model(model: str) -> str:
    """Derive a safe filename from the model string, e.g. 'zoedepth_output'."""
    name = model.split("/")[-1].split(":")[0]   # "zoedepth" from "zedge/zoedepth:fd854..."
    name = re.sub(r"[^\w\-]", "_", name)
    return f"{name}_output"