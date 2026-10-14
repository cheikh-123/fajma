/**
 * Lettre de référence (et sa contre-référence) en PDF : le document que le patient emporte à l'hôpital
 * ou chez le spécialiste. Les deux volets sont sur la même feuille — c'est ce qui circule en vrai, et
 * le soignant qui reçoit voit tout de suite ce qui a déjà été fait.
 */
import { PDFDocument, StandardFonts } from "pdf-lib";
import type { Referral } from "@/api/referrals";
import {
  GREEN,
  INK,
  M,
  MUTED,
  PAGE,
  RED,
  SIGNATURE_BLOCK_HEIGHT,
  WIDTH,
  drName,
  drawFooter,
  drawIssuerHeader,
  drawSignatureBlock,
  frDate,
  spacedTitle,
  spacedWidth,
  textAt,
  textRight,
  wrap,
  type Fonts,
} from "@/lib/pdf-common";

const SECTIONS = (r: Referral): [string, string][] =>
  (
    [
      ["Motif de la référence", r.reason],
      ["Histoire et examen clinique", r.summary],
      ["Examens et traitements déjà réalisés", r.done ?? ""],
      ["Ce qui est demandé au confrère", r.question ?? ""],
    ] as [string, string][]
  ).filter(([, value]) => value.trim().length > 0);

/** Un bloc « titre + texte » ; renvoie la nouvelle ordonnée. */
function block(
  page: ReturnType<PDFDocument["addPage"]>,
  f: Fonts,
  title: string,
  text: string,
  y: number,
  bottom: number,
) {
  if (y < bottom + 40) return y;
  textAt(page, title.toUpperCase(), M, y, 8.5, f.bold, GREEN);
  y -= 14;
  for (const line of wrap(text, f.font, 10.5, WIDTH)) {
    if (y < bottom) return y;
    textAt(page, line, M, y, 10.5, f.font, INK);
    y -= 15;
  }
  return y - 10;
}

export async function buildReferralPdf(r: Referral): Promise<Uint8Array> {
  const pdf = await PDFDocument.create();
  pdf.setTitle(`Lettre de référence ${r.reference}`);
  pdf.setAuthor(drName(r.issuer.full_name || r.from_doctor.full_name));
  pdf.setCreator("Fajma");
  let page = pdf.addPage(PAGE);
  const f: Fonts = {
    font: await pdf.embedFont(StandardFonts.Helvetica),
    bold: await pdf.embedFont(StandardFonts.HelveticaBold),
    italic: await pdf.embedFont(StandardFonts.HelveticaOblique),
  };

  let y = drawIssuerHeader(page, r.issuer, f) - 20;
  textRight(page, `Réf. ${r.reference}`, y, 9, f.bold);
  y -= 34;
  const title = "LETTRE DE RÉFÉRENCE";
  spacedTitle(page, title, M + (WIDTH - spacedWidth(title, 15, f.bold)) / 2, y, 15, f.bold);
  y -= 28;

  if (r.urgency !== "programmee") {
    textAt(page, r.urgency_label.toUpperCase(), M, y, 10, f.bold, RED);
    y -= 18;
  }
  textAt(page, `À l'attention de : ${r.destination}`, M, y, 10.5, f.bold);
  y -= 15;
  const where = [r.to_specialty, r.to_level_label, r.to_city].filter(Boolean).join(" · ");
  if (where) {
    textAt(page, where, M, y, 9.5, f.font, MUTED);
    y -= 15;
  }
  const who = [
    r.subject_name,
    r.patient?.birth_date ? `né(e) le ${frDate(r.patient.birth_date)}` : null,
    r.patient?.sex === "F" ? "sexe féminin" : r.patient?.sex === "M" ? "sexe masculin" : null,
  ]
    .filter(Boolean)
    .join(", ");
  textAt(page, `Concerne : ${who}`, M, y, 10.5, f.font);
  y -= 24;

  const bottom = 70 + SIGNATURE_BLOCK_HEIGHT + 20;
  for (const [heading, text] of SECTIONS(r)) y = block(page, f, heading, text, y, bottom);

  if (r.documents.length) {
    textAt(
      page,
      `Pièces jointes : ${r.documents.map((d) => d.title).join(", ")}`,
      M,
      y,
      9,
      f.italic,
      MUTED,
    );
    y -= 18;
  }
  for (const line of wrap(
    "Merci de bien vouloir renseigner la contre-référence ci-dessous (ou dans Fajma) et de la remettre au patient : " +
      "elle permet au soignant référent de poursuivre le suivi.",
    f.italic,
    9,
    WIDTH,
  )) {
    textAt(page, line, M, y, 9, f.italic, MUTED);
    y -= 12;
  }

  await drawSignatureBlock(pdf, page, f, {
    issuer: r.issuer,
    reference: r.reference,
    verifyUrl: `${window.location.origin}/verifier/${r.reference}`,
    createdAt: r.created_at,
    top: Math.min(y - 10, bottom - 10),
  });
  drawFooter(
    page,
    f,
    "Lettre de référence délivrée via Fajma. La contre-référence du confrère revient dans le dossier du patient.",
  );

  // Deuxième feuille : la contre-référence, remplie si elle existe, vierge sinon (à remplir à la main).
  page = pdf.addPage(PAGE);
  let y2 = PAGE[1] - 70;
  const title2 = "CONTRE-RÉFÉRENCE";
  spacedTitle(page, title2, M + (WIDTH - spacedWidth(title2, 14, f.bold)) / 2, y2, 14, f.bold);
  y2 -= 24;
  textAt(page, `Patient : ${r.subject_name} · référence ${r.reference}`, M, y2, 10, f.font);
  y2 -= 14;
  textAt(
    page,
    `Référé par : ${drName(r.issuer.full_name || r.from_doctor.full_name)}`,
    M,
    y2,
    10,
    f.font,
  );
  y2 -= 26;

  const answer = r.answer;
  const rows: [string, string][] = [
    ["Diagnostic retenu", answer?.diagnosis ?? ""],
    ["Ce qui a été trouvé et fait", answer?.body ?? ""],
    ["Traitement", answer?.treatment ?? ""],
    ["À poursuivre par le médecin référent", answer?.followup ?? ""],
  ];
  for (const [heading, text] of rows) {
    textAt(page, heading.toUpperCase(), M, y2, 8.5, f.bold, GREEN);
    y2 -= 14;
    if (text.trim()) {
      for (const line of wrap(text, f.font, 10.5, WIDTH)) {
        textAt(page, line, M, y2, 10.5, f.font, INK);
        y2 -= 15;
      }
      y2 -= 10;
    } else {
      // Lignes vides à remplir au stylo quand la réponse revient sur papier.
      for (let i = 0; i < 3; i++) {
        page.drawLine({
          start: { x: M, y: y2 },
          end: { x: M + WIDTH, y: y2 },
          thickness: 0.5,
          color: MUTED,
          opacity: 0.4,
        });
        y2 -= 20;
      }
      y2 -= 6;
    }
  }
  if (answer) {
    textAt(
      page,
      `Répondu le ${frDate(answer.answered_at ?? r.created_at)}${answer.doctor ? ` par ${drName(answer.doctor)}` : ""}` +
        (answer.on_paper ? " (contre-référence rapportée sur papier)" : ""),
      M,
      y2,
      9,
      f.italic,
      MUTED,
    );
  } else {
    textAt(page, "Nom, signature et cachet du médecin qui répond :", M, y2 - 10, 9, f.bold, GREEN);
  }
  drawFooter(
    page,
    f,
    "Volet à remettre au patient ou à saisir dans Fajma, pour que le suivi continue.",
  );
  return pdf.save();
}
