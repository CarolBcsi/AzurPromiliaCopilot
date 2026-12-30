# The ways of matching APC adds to Template (match_template_luma_glyph and others) are declared in the asset.py files by
# their name: they have to be there before any of them is imported, whatever is imported first
import module.base.button  # noqa: F401
