---
name: write-letter-or-cv
description: "Write a letter (cover letter, administration, complaint), a CV or help with a paperwork step, in clear and plain English, from the user's documents, and save the result in the output folder. Use when the user asks to write a letter, a CV, an application, or for help with a paperwork step."
quand: "Write a letter to my health insurer asking for a certificate, and save it as Word | Write a letter to my bank to change my address, as Word then PDF | Write me a letter | Redo my CV for a sales job | Help me write a complaint to my phone provider"
pas_pour: "copying or filing a letter already written (→ no skill) ; finding where a CV or a letter is saved (→ pc-map) ; filling in a form on a website (→ fill-a-web-form)"
---
## When to use
When the user asks for a letter, a CV, a cover letter, or help with a paperwork step.

## Steps
1. Find the purpose: to whom, what for, by when. If an essential piece of information is missing (the recipient, the subject), ask one single question.
2. Look for the useful information in the user's documents (the PC map says where their CVs and letters are) with fichiers__list_directory then bureautique__lire_word or pdf__lire_pdf. Copy only what the document needs.
3. Write the text first in an artifact (creer_artefact) so the user can read it.
4. If the request already says "as Word" or "as PDF", save it right away with bureautique__creer_word in the Letters subfolder of your output folder (or CV for a CV), then pdf__convertir_en_pdf if a PDF is asked for. Otherwise, offer to save it in one sentence.
5. Say in one sentence where the files are.

## Pitfalls to avoid
- Clear and plain English, short sentences, no pompous phrasing.
- Personal documents stay where they are: do not move or change anything in the user's paper folders.
- Never write an identity, social security or account number, a password or health information in a skill, a memory or an answer.
- Never make up a date, an address, a file number or a degree: leave a visible marker ("[contract number]") to fill in.
- Online form: follow the fill-a-web-form skill; never type a password or a card number, and always ask the user's agreement before submitting.
- To redo a Word file already saved: bureautique__creer_word with remplacer=true (Agent Local keeps a copy), or bureautique__remplacer_dans_word for one passage. Never through the Recycle Bin.
