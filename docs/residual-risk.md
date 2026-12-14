# Residual risk of the anonymisation

A one-page note for customers and for the legal review. Fill the fields in angle brackets before it goes out.

Status: template of 2026-12-06. Measured values of <date of the last measurement>.

## What the filter does

Customer material enters the Workbench through one door (`awb import`). Before a working session or a language
model sees a document, a filter on our own host replaces what identifies people and companies:

- every written form of the customer and of each registered person, company and place becomes a neutral code
  (`CUST-Q7M4`),
- names the register does not know are found by rules (titles, salutations, signatures, mail headers, legal forms,
  capitalised runs) and become numbered tokens (`[person 1]`); the owner's own name becomes `[owner]`,
- mail addresses, phone numbers, bank and tax numbers, addresses and secrets are found by their pattern,
- pictures and files that cannot be read as text are held back.

The originals and the list of names stay in a separate vault on the owner's side. No working session and no model
reads them. The work happens on the coded copies.

## Measured rate

We measure the filter with a fixed set of test documents that carry invented names in the shapes real material
has, the hard ones included. The last measurement:

- <N> test cases, <L> of them left a planted value in the output (<L/N> percent),
- <M> of them removed a harmless technical word (<M/N> percent). This costs quality and no privacy.

Example of the reading of 2026-12-06: 405 cases, 27 with a leak (6.7 percent), 45 with a loss (11.1 percent).

The test set is built to break the filter. The numbers are an upper view of the hard cases and no rate for normal
documents. We publish the number as it is and repeat the measurement with every release.

## What remains

The filter is a technical measure that lowers the risk. It is no guarantee. A name can stay in a copy when

- it is written in a shape no rule knows (an unusual layout, a nickname, a name inside a file path or host name),
- it looks like a normal word or a product name,
- it stands in a picture, a scan or a diagram that was let through after a manual check.

A value that stays is then visible to the working session and to the language model that reads the copy. The model
provider processes it under our contract with them (<provider, contract and region>) and does not use it for
training (<reference>).

## The process

1. Log. Every night a second, independent model reads the new coded copies and reports what still looks like
   personal data. The log holds the kind and the place (file and line), never the value.
2. Review. The owner checks each entry and marks it as a real miss or a false alarm.
3. Rules. A real miss is registered, so the filter removes it from then on. The affected copies are written
   again. A new shape goes into the test set, so the measured rate covers it.
4. Deletion on request. On the customer's word we delete the originals, the copies and the register entries of
   the project (<deletion period>) and confirm it in writing.
5. Report. A miss that reached a third party is reported to the customer within <period> with what, where and
   what we did.

## GDPR Art. 25

Art. 25 GDPR asks for data protection by design and by default: suitable technical and organisational measures,
with regard to the state of the art, the cost and the risk. Our measures are pseudonymisation at the entry (the
example the article itself names), a separated store for the originals and the names, work on coded
copies by default, a measured filter and the process above. The coded copies stay personal data in the sense of the
GDPR, because the register allows us to link them back. We treat them as such.

Contact for questions and for a deletion request: <name, mail>.
