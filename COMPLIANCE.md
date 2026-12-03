# Stockizen Daily - SEBI compliance map

What the email contains, which rule it serves, and what you must keep current.
Research summary only, not legal advice; confirm against the current SEBI
master circular for RAs and BSE (RAASB) guidance before go-live.

| In the email | Why | Source |
|---|---|---|
| "SEBI Registered Research Analyst INH000017675" under the masthead and in disclosures | RA must use the term with its registration number in communications | RA Regulations; Reg 21 (public media: name, registration status, financial interest) |
| "About this email" (general commentary, not a research report, not personalised) | General market commentary/trends are outside the "research report" definition; we still add full disclosures because companies are named | Reg 2(w); SEBI RA FAQs (Jul 2025) |
| Registration block: name, type, registration date, BSE enlistment no., registered office, contact, principal officer, compliance officer | Registration details to clients/website; BSE Ltd is the RAASB | RA Guidelines 8 Jan 2025; Reg 19A website; MITC |
| Standard caution (SEBI / BSE (RAASB) / NISM "in no way guarantee...") + "Investment in securities market is subject to market risks..." | Mandatory caution in advertisements and client terms | Advertisement Code for IAs/RAs (5 Apr 2023); MITC (17 Feb 2025) |
| Conflicts of interest: financial interest, 1% holding, compensation (12 months), officer/director, public offer, market making, other material conflict, per named company | Disclosures in research reports and public appearances | Reg 19 |
| Use of AI (extent of use) | RAs must disclose the extent of AI tool use; responsibility stays with the RA | Reg 19(vii) (Third Amendment, Dec 2024); RA Guidelines 8 Jan 2025 |
| No assured returns, no handling of funds, fees via banking channels only, verify on SEBI list | Investor Charter dos and don'ts; MITC | Investor Charter for RAs; MITC |
| Grievance officer, 21-day resolution, SCORES, SMART ODR, links to Investor Charter, MITC, complaints data | Grievance redressal and display requirements | Investor Charter; ODR master circular |
| "Presented by" box marked Advertisement with BSE approval ref | Content promoting RA services is an advertisement and needs prior approval | Advertisement Code; SEBI clarification 24 Oct 2024 (research reports are ads only if they promote RA services) |
| No performance claims, no superlatives ("No. 1", "best research"), no buy/sell/target/stop-loss | Advertisement Code bans past-performance references and superlatives; MITC: no assured returns | Advertisement Code; MITC; enforced by `scripts/compliance.py` |
| Unsubscribe + consent line + privacy link | Email consent and data protection | DPDP Act 2023; email best practice |

## What the gate now blocks
- Any `[FILL]` left in `config/compliance.yaml`.
- Conflict-of-interest declaration older than 35 days (update monthly; the 1%
  test is as of the previous month end).
- Superlatives about the firm, performance/return claims, targets, stop-loss,
  entry levels, invented numbers or links (existing rules).
- Soft flag: if a named company is in your `financial_interest` list, the gate
  reminds you that Regulation 16 trading restrictions apply around publication.

## Keep current
1. `config/compliance.yaml` → `conflicts`: monthly, and immediately when holdings change.
2. `ai_use`: must describe how each issue is really produced (e.g. whether a
   person reviews it before sending).
3. `promo.approval_ref`: any change to the services box needs fresh approval.
4. `part_time_ra_note`: fill if Stockizen is registered as a part-time RA.
5. Never promote distribution/broking services (e.g. WealthZenX broking) in this
   email: RA rules require client-level segregation of research and distribution.

## To check before launch
- Data rights: F&O positioning comes from NSE's public participant-wise OI
  file, and cash flows are NSE's provisional FII/DII figures quoted by media.
  Confirm NSE's terms allow showing these in a free commercial email, with
  "Source: NSE" attribution.
- Whether SEBI's proposed common advertisement code (which would replace prior
  approval with post-issue reporting for most ads) has been notified; until
  then, keep taking BSE prior approval for the services box.
- That the website pages linked in the footer exist: Disclaimer, MITC,
  Investor Charter, monthly complaints data, Privacy policy.
