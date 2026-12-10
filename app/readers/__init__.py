"""Reader package: the AI perception boundary of the pipeline.

Each module turns one attachment type into typed evidence rows. Nothing in this
package decides coverage, fraud or an amount; that stays in ``app.agents``.
"""

from . import image_reader, pdf_reader

__all__ = ["image_reader", "pdf_reader"]
