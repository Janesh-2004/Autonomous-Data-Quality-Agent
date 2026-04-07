"""
Pages package for frontend
"""
from .upload import render_upload_page
from .reports import render_reports_page
from .ai_analysis import render_ai_analysis_page
from .adqa import render_adqa_page
from .transform import render_transform_page
from .compare import render_compare_page
from .relational import render_relational_page  # NEW

__all__ = [
    'render_upload_page',
    'render_reports_page',
    'render_ai_analysis_page',
    'render_adqa_page',
    'render_transform_page',
    'render_compare_page',
    'render_relational_page'  # NEW
]
