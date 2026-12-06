"""Backup Analysis -> teklif girdileri (kalem listesi, mühendislik, teknik açıklamalar, teyit). Gövde: pricing.py."""
from __future__ import annotations

from ..pricing import (EngRow, PricingDraft as OfferInputs, Product, Technical, build_draft)

build_offer_inputs = build_draft

__all__ = ["OfferInputs", "Product", "EngRow", "Technical", "build_draft", "build_offer_inputs"]
