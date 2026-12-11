import logging
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.config import settings
from app.mcp_server.tools._shared import (
    render_failed_message,
    require_resume,
    require_structured,
)
from app.pdf import PDFRenderError, render_resume_pdf
from app.schemas.models import PageFitSettings
from app.services.page_fit import count_pdf_pages, print_margins, resume_print_url

logger = logging.getLogger(__name__)


def _saved_print_settings(resume: dict[str, Any]) -> PageFitSettings:
    """Use the builder's saved layout when an export caller gives no override."""
    saved = resume.get("template_settings")
    if not isinstance(saved, dict):
        return PageFitSettings(sectionSpacing=3, itemSpacing=3, accentColor="orange")

    margins = saved.get("margins")
    margins = margins if isinstance(margins, dict) else {}
    spacing = saved.get("spacing")
    spacing = spacing if isinstance(spacing, dict) else {}
    font_size = saved.get("fontSize")
    font_size = font_size if isinstance(font_size, dict) else {}

    return PageFitSettings(
        template=saved.get("template", "harvard-classic"),
        pageSize=saved.get("pageSize", "A4"),
        marginTop=margins.get("top", 15),
        marginBottom=margins.get("bottom", 15),
        marginLeft=margins.get("left", 15),
        marginRight=margins.get("right", 15),
        sectionSpacing=spacing.get("section", 3),
        itemSpacing=spacing.get("item", 3),
        lineHeight=spacing.get("lineHeight", 3),
        fontSize=font_size.get("base", 3),
        headerScale=font_size.get("headerScale", 3),
        headerFont=font_size.get("headerFont", "serif"),
        bodyFont=font_size.get("bodyFont", "sans-serif"),
        compactMode=saved.get("compactMode", False),
        showContactIcons=saved.get("showContactIcons", False),
        accentColor=saved.get("accentColor", "orange"),
    )


async def export_resume_pdf(
    resume_id: str,
    output_path: str | None = None,
    print_settings: PageFitSettings | None = None,
) -> dict[str, Any]:
    """Render a saved resume to PDF and report its page count. Needs the web frontend running. Overwrites an existing file at output_path."""
    resume = await require_resume(resume_id)
    require_structured(resume)
    fit = print_settings or _saved_print_settings(resume)
    path = (
        Path(output_path).expanduser()
        if output_path
        else settings.data_dir / "exports" / f"{resume_id}-{fit.template}.pdf"
    )
    if path.suffix.lower() != ".pdf":
        raise ToolError("output_path must end with .pdf")
    try:
        pdf_bytes = await render_resume_pdf(
            resume_print_url(resume_id, fit), fit.pageSize, margins=print_margins(fit)
        )
    except PDFRenderError as e:
        logger.error("PDF render failed for %s: %s", resume_id, e)
        raise ToolError(render_failed_message()) from e
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf_bytes)
    return {
        "path": str(path.resolve()),
        "page_count": count_pdf_pages(pdf_bytes),
        "bytes": len(pdf_bytes),
        "template": fit.template,
        "page_size": fit.pageSize,
    }
