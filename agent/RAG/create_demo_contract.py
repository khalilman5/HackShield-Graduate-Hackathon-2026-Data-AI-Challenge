"""Create the fictional, bilingual motor contract used to test shared retrieval."""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

PAGES = [
    ("Policy schedule / Conditions particulieres", [
        ("ARTICLE 1 - Fictional policy and insured vehicle",
         "This is a fictional test contract, reference DEMO-MOTOR-001. It creates no insurance rights. "
         "For this test only, the insured vehicle is a white Ford Fiesta, registration TEST-202. "
         "Coverage applies from 1 December 2026 through 31 December 2026 inclusive, in Morocco. "
         "A different vehicle, date or territory requires verification against the applicable policy schedule."),
        ("ARTICLE 2 - Contract interpretation and evidence",
         "Coverage depends on the reported loss, the insured vehicle, the period of cover and all applicable exclusions. "
         "An image showing damage does not by itself establish when or how the damage occurred. "
         "Review the coverage articles together with Articles 6, 7, 8 and 9. "
         "The retrieval of a clause is not a decision accepting or rejecting a claim."),
    ]),
    ("Damage coverage / Garanties dommages", [
        ("ARTICLE 3 - Windscreen and glass coverage / Bris de glace",
         "Accidental breakage of the insured vehicle's windscreen, rear window or side windows is covered "
         "when the damage occurs during the insured period. Stone impact and accidental glass cracking are included. "
         "Cosmetic marks that do not break the glass are excluded from this glass guarantee. "
         "The deductible is EUR 75 per glass incident and the maximum payment is EUR 1000 per incident. "
         "The claimant must connect the glass damage to the reported incident. The exclusions in Article 6 apply."),
        ("ARTICLE 4 - Accidental collision / Dommages collision",
         "Physical damage to the insured vehicle caused by an accidental collision with another vehicle or a fixed object "
         "is covered, including a rear-end impact while the insured vehicle is stationary. Covered physical parts may include "
         "the bumper, boot lid, body panels and lights. The deductible is EUR 250 and the maximum payment is EUR 10000 "
         "per collision. General exclusions and the policy schedule remain applicable."),
    ]),
    ("Coverage boundaries / Limites des garanties", [
        ("ARTICLE 5 - Injury and third-party losses",
         "The own-damage benefits in Articles 3 and 4 do not pay medical expenses, personal injury compensation or "
         "damage to a third party's vehicle. An injury report must be assessed under a separately purchased liability or "
         "personal accident guarantee; no such guarantee is included in this fictional contract. "
         "A report of neck pain alone does not establish a covered own-vehicle repair cost."),
        ("ARTICLE 6 - General exclusions / Exclusions generales",
         "Damage deliberately caused by the claimant, pre-existing damage and ordinary wear and tear are excluded. "
         "Damage outside the insured dates or territory is excluded. Driving while intoxicated is excluded only when "
         "reliable evidence establishes the excluded circumstances. An inconsistency or a low-confidence image detection "
         "alone is not sufficient to establish intentional conduct or an exclusion."),
    ]),
    ("Claim duties / Obligations de declaration", [
        ("ARTICLE 7 - Reporting the incident / Declaration du sinistre",
         "The claimant must report the incident within five working days after becoming aware of it and provide "
         "the policy reference, accident date and place, vehicle identification and a description of what happened. "
         "When photos and a written report appear to describe different damage, request clarification and additional "
         "source evidence before reaching a conclusion. A late report requires review of the circumstances and does not "
         "automatically prove fraud."),
        ("ARTICLE 8 - Supporting documents / Pieces justificatives",
         "Provide damage photos, a repair estimate or invoice and the accident statement when available. "
         "For a collision, include the other vehicle details and a police reference if police attended. "
         "Repair amounts must be supported by an estimate or invoice; do not infer costs from an image confidence score. "
         "Preserve original documents and explain any discrepancies between the invoice, images and reported event."),
    ]),
    ("Fraud review / Examen de fraude", [
        ("ARTICLE 9 - False declarations and fabricated evidence / Fausses declarations",
         "A knowingly false material statement, a fabricated repair invoice, a manipulated photo submitted to misrepresent "
         "the incident or an intentional duplicate claim must be referred for investigation. "
         "A fraud finding requires supporting evidence of deliberate deception. Missing information, OCR mistakes, "
         "conflicting accounts or different damage types alone must not be treated as established fraud. "
         "Link every concern to the original evidence items and give the claimant an opportunity to clarify."),
        ("ARTICLE 10 - Duplicate payments and recoveries",
         "The same repair expense must not be paid twice. Compare invoice numbers, vehicle identity, loss dates and "
         "previous payments when available. A shared damage category or similar photograph alone does not establish a "
         "duplicate claim. Unconfirmed duplication must remain a review concern until supported by records."),
    ]),
]


def create_contract(output=None):
    output = Path(output) if output else Path(__file__).resolve().parent / "demo" / "fictional_motor_contract.pdf"
    output.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="DemoBody", fontName="Helvetica", fontSize=11, leading=17, spaceAfter=14))
    styles.add(ParagraphStyle(name="DemoArticle", fontName="Helvetica-Bold", fontSize=12, leading=17, spaceBefore=12, spaceAfter=9))
    styles.add(ParagraphStyle(name="DemoTitle", fontName="Helvetica-Bold", fontSize=20, leading=26, spaceAfter=18, textColor=colors.HexColor("#18324f")))

    def decorate(canvas, doc):
        canvas.setFillColor(colors.HexColor("#9c2727"))
        canvas.setFont("Helvetica-Bold", 9)
        canvas.drawString(20 * mm, A4[1] - 17 * mm, "FICTIONAL TEST CONTRACT - NO REAL INSURANCE COVER")
        canvas.setFillColor(colors.HexColor("#536476"))
        canvas.setFont("Helvetica", 9)
        canvas.drawString(20 * mm, 15 * mm, "VeriClaim demo | DEMO-MOTOR-001")
        canvas.drawRightString(A4[0] - 20 * mm, 15 * mm, f"Page {doc.page} / {len(PAGES)}")

    story = []
    for index, (title, articles) in enumerate(PAGES):
        if index:
            story.append(PageBreak())
        story.append(Paragraph(title, styles["DemoTitle"]))
        story.append(Paragraph("Motor insurance - demonstration wording", styles["Normal"]))
        story.append(Spacer(1, 8 * mm))
        for heading, text in articles:
            story.append(Paragraph(heading, styles["DemoArticle"]))
            story.append(Paragraph(text, styles["DemoBody"]))
    document = SimpleDocTemplate(str(output), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                 topMargin=30 * mm, bottomMargin=25 * mm, title="Fictional motor contract - VeriClaim test")
    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return output


if __name__ == "__main__":
    print(create_contract())
