"""SimpleFIN transaction categorization.

Default rules are seeded once on init. The applier walks rules in
priority order (lower first) and assigns the first regex that matches
the payee/description. Manual overrides via the PATCH endpoint set
`category_manual=True` so re-running auto-categorize doesn't clobber them
(unless the caller passes `force=True`).
"""
from __future__ import annotations
import re
from typing import Optional


# Lowercase free-form labels. Add/remove via the rules table — these
# are just the seeded defaults shown until the user customizes.
#
# Pattern hygiene:
#  - Prefer per-alternative `\b<word>` (leading boundary only) over
#    `\b(a|b)\b` — the trailing boundary fails when an alternative ends
#    in a non-word char (`disney+`, `apple.com`) or when the merchant
#    string runs straight into a store number.
#  - Use `s?` to handle banks-strip-apostrophes (MCDONALDS, DOMINOS).
#  - Use `\w*` after a stem when the merchant string concatenates
#    suffixes (LAWNWORKS contains "lawn" but `\blawn\b` won't match it).
#
# These defaults are best-effort: national brands and generic words seen on
# US bank and credit-card statements. Missed merchants are easy to
# add with `POST /api/simplefin/category-rules` (regex + category).
DEFAULT_RULES: list[tuple[int, str, str]] = [
    # priority, pattern (case-insensitive regex), category

    # 5 — Internal money movements. Catch first so paying a CC from
    # checking doesn't get tagged "transfer" by the lower-priority
    # generic rule AND end up matching a merchant keyword.
    #
    # The `citi card` / `online payment` / `autopay` alternatives matter:
    # the bank side reads "CITI CARD ONLINE DES:PAYMENT", the card side
    # "ONLINE PAYMENT, THANK YOU". A payment that matches nothing here would
    # count as bank spending on top of the card charges it pays for.
    # Only ISSUER-NAMED payments belong here. A bare `autopay` or
    # `online payment` alternative looks tempting but matches ordinary bills
    # — "SPECTRUM AUTOPAY", "GEICO AUTOPAY" — and relabelling those as
    # transfers pulls them out of their spending category and out of
    # subscription detection. The money math no longer depends on this rule
    # (cashclass decides that), so keep it narrow.
    (5, r"(\bcredit\s*card\s*payment|\bpayment\s*to\s*crd|\bcc\s*payment|"
        r"\bciti\s*card|\bciti\s*credit|\bciti\s*autopay|"
        r"\bchase\s*credit|\bamex\s*credit|\bamz_storecrd|\bmylowe|"
        r"\bcapital\s*one\s*credit|\bbank\s*of\s*america\s*credit|"
        r"\bdiscover\s*card\s*payment|\bonline\s*banking\s*payment|"
        r"\bonline\s*scheduled\s*payment\s*to\s*acct)",
        "transfer"),

    # 10 — Specific national-chain restaurants (high-confidence matches).
    (10, r"\b(dominos?|mcdonalds?|chick-fil-a|chipotle|starbucks|dunkin|"
         r"paneras?|wendys?|taco\s*bell|burger\s*king|chick\s*fil|"
         r"kfc|popeyes|five\s*guys|in-?n-?out|shake\s*shack|"
         r"pizza\s*hut|little\s*caesars|papa\s*john|jimmy\s*john|"
         r"jersey\s*mike)\b", "dining"),

    # 12 — Generic dining keywords + Toast/DoorDash/Cantaloupe (vending)
    # POS prefixes that overwhelmingly indicate restaurants/food.
    (12, r"(\btavern|\bbistro|\bsushi|\btaco\b|\btacos\b|\bsubs\b|"
         r"\bbagels?\b|\bkitchen|\bgrill|\bbrewery|\beatery|\bcafe|"
         r"\bburger\b|\bpatisserie|\bcreperie|\bpub\b|\brestaurant|"
         r"\bbreadwork|\bbakery|\btrattoria|\bosteria|\bristorante|"
         r"\bsteakhouse|\bnoodle|\bramen|\bwing\s*stop|"
         r"\bpizza\b|\bpizzer|\bdiner\b|\bpancake|\bbreakfast\s*house|"
         r"\bcoffee\b|\btea\s*shop|\bwinery|\bcreamery|\bcafeteria|"
         r"\btst\*|\bdd\s*\*|\btoast\s*pos|\bctlp\*|\bvending)", "dining"),

    # 15 — Food delivery apps.
    (15, r"\b(uber\s*eats|doordash|grubhub|seamless|postmates|caviar|"
         r"instacart)\b", "dining"),

    # 18 — Pets: vet, groomer, daycare, food.
    (18, r"(\bpetsmart|\bpetco|\bchewy\b|\bpetmeds|"
         r"\banimal\s*hosp|\bveterinar|\bgroomer|"
         r"\bkennel|\bpet\s*food|\bpet\s*supplies|"
         r"\bdog\s*walker|\bdog\s*trainer)", "pets"),

    # 20 — Groceries.
    (20, r"\b(aldi|costco|food\s*lion|giant\s*eagle|harris\s*teeter|krogers?|"
         r"lidl|publix|safeway|sams?\s*club|sprouts|stop\s*&?\s*shop|"
         r"trader\s*joes?|wegmans|whole\s*foods)\b",
         "groceries"),

    # 22 — Auto/satellite subscriptions before generic subscriptions.
    (22, r"(\bonstar|\bsirius\b|\bsirius\s*xm|\bsxm\*)",
         "subscriptions"),

    # 25 — Fuel + car wash. Apostrophe-tolerant for "SAM'S".
    (25, r"(\bshell\b|\bexxonmobil|\bexxon\b|\bchevron|\bbp\b|\bsunoco|"
         r"\bsheetz|\bwawa|\b7-eleven|\bvalero|\bcircle\s*k|"
         r"\bquick\s*trip|\braceway|\bsam'?s\s*(fuel|gas)|\bkwik\s*trip)",
         "fuel"),

    # 28 — Auto loan + maintenance.
    (28, r"(\bgm\s*financial|\btoyota\s*financial|\bhonda\s*financial|"
         r"\bally\s*auto|\bcapital\s*one\s*auto|\bvalvoline|"
         r"\bjiffy\s*lube|\bmidas\b|\bfirestone|\bgoodyear|"
         r"\bpep\s*boys|\bautozone|\badvance\s*auto|\brivian\b)", "auto"),

    # 30 — Big-box / general retail.
    (30, r"\b(amazon|amzn|target|walmart|best\s*buy|home\s*depot|lowes?|"
         r"ikea|kohls?|tjmaxx|marshalls|ross\s*stores|nordstrom|"
         r"macys|jcpenney|sears|costco\s*online|google\s*store)\b",
         "shopping"),

    # 32 — Home furnishings + crafts. Drop trailing \b for `article`
    # (often followed by store number) and use `(and|&)` for "Floor and
    # Decor" / "Floor & Decor" both.
    (32, r"(\bwest\s*elm|\bpottery\s*barn|\bcrate\s*&?\s*barrel|"
         r"\bcontainer\s*store|\bsherwin-?williams|"
         r"\bfloor\s*(and|&)\s*d[e\xe9]cor|"
         r"\barticle\s+\d|\bhobby\s*lobby|\bmichaels|"
         r"\bace\s*hardware|\btrue\s*value|\bharbor\s*freight|"
         r"\bdyson|\bwallpaper)", "shopping"),

    # 33 — Apparel + boutique. Apostrophe-tolerant where bank statements
    # commonly drop them (VICTORIA'S); generic `\w+\s*boutique`
    # catches the long tail of small clothing/gift shops.
    (33, r"(\blucky\s*brand|\baerie\b|"
         r"\bvictoria'?s?\s*secret|\bulta\b|\bdsw\b|"
         r"\blush\s+\d|\bnike\b|\badidas|\bunder\s*armour|"
         r"\bold\s*navy|\bgap\b|\bj\.?crew|\bbanana\s*republic|"
         r"\bh&m\b|\bzara\b|\bforever\s*21|\bexpress\b|\bloft\b|"
         r"\bann\s*taylor|\b\w+\s*boutique\b|\bgeneral\s*store|"
         r"\boutfitters?\b)", "shopping"),

    # 34 — Online marketplaces.
    (34, r"\b(etsy|ebay|aliexpress|temu|shein|wayfair|"
         r"poshmark|mercari|stockx)\b", "shopping"),

    # 35 — Software / streaming subscriptions. Per-alt leading \b only
    # because alternatives end in non-word chars (`disney+`, `apple.com`).
    (35, r"(\bnetflix|\bspotify|\bhulu|\bdisney\+|\bhbo\b|\bhbomax|"
         r"\bparamount|\bapple\.com|\bopenai|\bgithub|"
         r"\baws\b|\bgoogle\s*storage|\bgoogle\s*\*workspace|"
         r"\bgoogle\s*one|\bdropbox|\badobe|\bnotion|\bdiscord|"
         r"\b1password|\bcanva|\bzoom\b|\bslack\b|\byoutube|"
         r"\bgoogle\s+google|\bgooglepayme|"
         r"\bperplexity|\bclaude\b|\bchatgpt|\bicloud|"
         r"\bmembership\s*fee|\bsquarespace|\bsqsp\*|\bcrunchyroll)",
         "subscriptions"),

    # 40 — Travel: flights, hotels, lodging. `folio` and `arrive depart`
    # are hotel-statement vocabulary; `inn on` is a common hotel name. `american0…` is AA's ticket-number
    # descriptor ("AMERICAN0010000000000") — no `\b` after
    # it, and never a bare `american` (American Eagle, American Express).
    # WDW / DLR / DCL are Disney World, Disneyland Resort and Disney Cruise
    # Line; `disney+` (streaming) is claimed at priority 35 first.
    (40, r"(\bdelta\b|\bamerican\s*airlines|\bamerican\s*0\d{9,}|\bunited\s*air|"
         r"\bsouthwest\s*air|\bjetblue|\balaska\s*air|"
         r"\bhilton|\bmarriott|\bhyatt|\bairbnb|\bvrbo|"
         r"\bhertz|\benterprise\s*rent|\bavis\b|"
         r"\bbooking\b|\bexpedia|\bkayak|\btrivago|\bpriceline|\borbitz|"
         r"\binn\s*on\b|"
         r"\bfolio\s+\w\s+\w|\barrive\s*depart|"
         r"\bwdw\b|\bdlr\b|\bdcl\b|\bwalt\s*disney\s*world|"
         r"\bdisney\s*(resorts?|cruise|vacation)|"
         r"\britz[\s-]*carlton|\bwestin\b|\bfour\s*seasons)", "travel"),

    # 42 — Entertainment: tickets, museums, events.
    (42, r"(\betix\b|\bticketmaster|\bstubhub|\bseatgeek|"
         r"\bamphithea|\bmuseum|\baquarium|"
         r"\btheatre|\btheater|\bcinema|\bimax|\bamc\s*theatres|"
         r"\bregal\s*cinemas|\bbotanic\s*garden|\bzoo\b|"
         r"\bnintendo|\bbattle[\s.]*net\b|\bsteam\s*games)",
         "entertainment"),

    # 45 — Transport. `subway` lives here, not dining (NYC > sandwich).
    (45, r"(\buber\b|\blyft\b|\btaxi\b|\bmetro\b|\bmta\b|\bbart\b|"
         r"\bcaltrain|\bamtrak|\bsubway|\bparking|"
         r"\bspothero|\bparkmobile|"
         r"\bpaybyphone|\bzipcar)", "transport"),

    # 48 — Home services. Generic words only: add your own contractors as
    # rules. Somebody paid by Zelle needs one, or the priority-90 transfer
    # rule claims the payment.
    (48, r"(\blawn\w*|\blandscape\w*|\bpools?\s*and\s*spas?|"
         r"\bpool\s*service|\bplumb|\bhvac|\bpest\s*control|"
         r"\bcleaning\b)",
         "home_services"),

    # 50 — Utilities + telecom (phone collapsed in here intentionally —
    # most users don't separate "internet" from "phone bill").
    (50, r"(\b(?:alabama|appalachian|consumers|georgia|idaho|pacific|rocky\s*mountain)\s*(?:power|energy)\b|"
         r"\bameren\b|\bat&t|\bcity\s*of|\bcomcast|\bcon\s*ed\b|\bcricket\s*wireless|"
         r"\bdominion\s*energy|\bduke\s*energy|\belectric\s*co|\bentergy|\beversource|"
         r"\bgas\s*co|\bgoogle\s*fi|\bmint\s*mobile|\bmunicipal\s*water|\bnational\s*grid\b|"
         r"\bnatural\s*gas|\bpg&?e\b|\bpower\s*(?:&|and)\s*light\b|\bsewer\s*dept|"
         r"\bsolid\s*was\w*|\bspectrum|\bsprint\s*wireless|\bstarlink|\bt-?mobile|"
         r"\btrash\s*service|\bverizon|\bwaste\s*management|\bwater\s*dept|"
         r"\bxcel\s*energy|\bxfinity)",
         "utilities"),

    # 55 — Health: medical, dental, lab, pharmacy.
    (55, r"(\bcvs\b|\bwalgreens|\brite\s*aid|\bpharmacy|\bkaiser|"
         r"\bhospital|\bdental|\bdentistry|\bdentist|\borthodont|"
         r"\boptom|\bvision\s*center|\boral\s*surger|"
         r"\bchiropract|\blaboratory\s*corp|\blabcorp|"
         r"\bmd\s*office|\bmedical\s*center|\bclinic\b)", "health"),

    # 57 — Personal care / haircuts. Separate from health on purpose.
    (57, r"(\bgreat\s*clips|\bsupercuts|\bfantastic\s*sams|"
         r"\bhair\s*cuttery|\bsalon\b|\bbarber|\bnail\s*salon|"
         r"\bspa\s*services)", "personal_care"),

    # 60 — Insurance. `pol\b` deliberately omitted — too broad.
    (60, r"\b(state\s*farm|geico|progressive|allstate|liberty\s*mutual|"
         r"insurance|polic(y|ies)|usaa\s*ins)\b", "insurance"),

    # 65 — Housing.
    (65, r"\b(rent\s*pmt|mortgage|hoa\s*dues?|property\s*mgmt|lease)\b",
         "housing"),

    # 70 — Fitness.
    (70, r"\b(gym|fitness|peloton|crossfit|yoga|pilates|orange\s*theory|"
         r"barre|equinox|24\s*hour\s*fitness|planet\s*fitness)\b",
         "fitness"),

    # 75 — Income (matches inflows; outflow side ignores it).
    # `payroll` carries no word boundary at all: processors write
    # "DES:PAYROLL123" (a digit follows) and "ACME_PAYROLL123" (embedded).
    #
    # Deliberately NOT `direct deposit` — that's the delivery mechanism, not
    # the source. A transfer in from another brokerage arrives as a
    # "DIRECT DEPOSIT" too, and cashclass reads this category as an income
    # signal, so a loose rule here silently becomes phantom income there.
    (75, r"(payroll|\bsalary|\bpaycheck|\bwages?|\bearnings|"
         r"\breimburs)", "income"),
    (80, r"\b(interest|dividend|treasury|bond\s*inc)\b", "interest"),
    (85, r"\b(atm\b|cash\s*withdraw|withdrawal\b)\b", "cash"),

    # 89 — A PayPal purchase is never an own-account move, so it must not
    # fall to the priority-90 `paypal` transfer rule: card-side `PAYPAL *X`
    # and bank-side `PAYPAL DES:PURCHASE|INST XFER ID:<merchant>`. Last of
    # the spend rules so every merchant rule above gets the row first.
    (89, r"(\bpaypal\s*\*|\bpaypal\b.*\bdes:\s*(purchase|inst\s*xfer)"
         r"\s+id:(?!\s*x{3}))", "shopping"),

    # 90 — Generic transfers (not the CC-payment dialect at priority 5).
    (90, r"\b(transfer\b|xfer|zelle|venmo|paypal|cash\s*app|"
         r"check\s*#?\s*\d+)\b", "transfer"),

    # 95 — Taxes.
    (95, r"(\birs\b|\btax\s*pmt|\bstate\s*tax|\bfederal\s*tax|"
         r"\bintuit.{0,10}turbotax|\bturbotax|\bh&r\s*block|"
         r"\btax\s*prep)", "taxes"),

    # 96 — Government fees.
    (96, r"(\bpassport\s*fees?|\bdmv\b|\btoll\s*authority|\bcourthouse|"
         r"\bstate\s*fee|\bcounty\s*tax|\bgov\s*\*)",
         "government"),
]


# Categories that only make sense on money going OUT. Applying one to an
# inflow would file a paycheck as a purchase, as most of these rules outrank
# the priority-75 income rule. An employer can also be a vendor, so the
# direction decides.
OUTFLOW_ONLY_CATEGORIES = {
    "auto", "dining", "entertainment", "fitness", "fuel", "government",
    "groceries", "health", "home_services", "housing", "insurance",
    "personal_care", "pets", "shopping", "subscriptions", "taxes",
    "transport", "travel", "utilities",
}

# Categories legitimately reachable by an inflow.
INFLOW_CATEGORIES = {"income", "interest", "transfer", "cash"}


def seed_default_rules(session) -> int:
    """Reconcile the `default` rules in the DB with the current
    `DEFAULT_RULES` list:
      - insert any (pattern, category) pair that isn't there
      - delete any `source='default'` row whose (pattern, category) is
        no longer in the list (so a typo fix in a release doesn't
        leave the buggy old rule competing with the new one)
      - update priority on existing rows that drifted from the list

    Idempotent. Returns the count of newly inserted rows.
    """
    from sqlmodel import select
    from ..db.models import CategoryRuleRow

    desired = {(pattern, category): priority for priority, pattern, category in DEFAULT_RULES}
    existing = session.exec(
        select(CategoryRuleRow).where(CategoryRuleRow.source == "default")
    ).all()

    existing_keys = {(r.pattern, r.category) for r in existing}

    # Drop rules removed from DEFAULT_RULES.
    for r in existing:
        if (r.pattern, r.category) not in desired:
            session.delete(r)

    # Update priority on rows whose key still exists but priority drifted.
    for r in existing:
        key = (r.pattern, r.category)
        if key in desired and r.priority != desired[key]:
            r.priority = desired[key]
            session.add(r)

    # Insert new rules.
    inserted = 0
    for (pattern, category), priority in desired.items():
        if (pattern, category) in existing_keys:
            continue
        session.add(CategoryRuleRow(
            pattern=pattern, category=category, priority=priority, source="default",
        ))
        inserted += 1

    session.commit()
    return inserted


def _compiled_rules(session) -> list[tuple[re.Pattern, str]]:
    """Return all rules ordered by priority, with safely compiled regexes.

    Rules with invalid regex are silently dropped so a malformed user
    entry can't break the whole categorizer. The error is rare in
    practice (the PATCH endpoint validates on insert).
    """
    from sqlmodel import select
    from ..db.models import CategoryRuleRow
    rules = session.exec(
        select(CategoryRuleRow).order_by(
            # Ties go to the older rule. By age, not id: SQLite gives a freed
            # id to the next row, and a rule put back keeps its age.
            CategoryRuleRow.priority, CategoryRuleRow.created_at, CategoryRuleRow.id,
        )
    ).all()
    out: list[tuple[re.Pattern, str]] = []
    for r in rules:
        try:
            out.append((re.compile(r.pattern, re.IGNORECASE), r.category))
        except re.error:
            continue
    return out


def categorize_text(
    text: str,
    compiled: list[tuple[re.Pattern, str]],
    *,
    direction: Optional[str] = None,
) -> Optional[str]:
    """First matching rule wins, in priority order.

    `direction` is 'in' for an inflow, 'out' for an outflow, None to skip
    the check (kept so existing callers and user-driven rule previews
    behave as before). On an inflow, spend-only categories are passed over
    rather than matched — see `OUTFLOW_ONLY_CATEGORIES`.
    """
    if not text:
        return None
    for pat, cat in compiled:
        if direction == "in" and cat in OUTFLOW_ONLY_CATEGORIES:
            continue
        if pat.search(text):
            return cat
    return None


def categorize_all(session, *, force: bool = False) -> int:
    """Apply rules to all transactions (or all without a category, if
    force=False). Returns count of rows updated.

    Manual overrides (`category_manual=True`) are skipped unless
    `force=True`."""
    from sqlmodel import select
    from ..db.models import SimpleFINTransactionRow

    compiled = _compiled_rules(session)
    if not compiled:
        return 0

    q = select(SimpleFINTransactionRow)
    if not force:
        q = q.where(SimpleFINTransactionRow.category_manual == False)  # noqa: E712
    rows = session.exec(q).all()

    updated = 0
    for row in rows:
        text = " ".join([row.payee or "", row.description or ""]).strip()
        new_cat = categorize_text(text, compiled, direction=_direction(row))
        changed = False
        if new_cat != row.category:
            row.category = new_cat
            changed = True
        # `force=True` means "treat this row as auto-categorized again":
        # clear the manual flag so future non-force runs pick it up
        # naturally instead of treating the rule-derived value as a
        # manual override that mustn't be touched.
        if force and row.category_manual:
            row.category_manual = False
            changed = True
        if changed:
            session.add(row)
            updated += 1
    if updated:
        session.commit()
    return updated


def categorize_rows(session, ids) -> list[tuple[int, Optional[str], Optional[str]]]:
    """Apply the rules to these transactions only, leaving hand-set ones alone.
    Returns (id, was, now) of each one that changed. Does not commit.

    A rule added or edited refiles its own rows this way; running everything
    would also clear rows whose rule was deleted earlier."""
    from sqlmodel import select
    from ..db.models import SimpleFINTransactionRow

    compiled = _compiled_rules(session)
    if not compiled:
        return []
    want = set(ids)
    out: list[tuple[int, Optional[str], Optional[str]]] = []
    for row in session.exec(select(SimpleFINTransactionRow).where(
        SimpleFINTransactionRow.category_manual == False  # noqa: E712
    )).all():
        if row.id not in want:
            continue
        new_cat = categorize_one(row, compiled)
        if new_cat != row.category:
            out.append((row.id, row.category, new_cat))
            row.category = new_cat
            session.add(row)
    session.flush()
    return out


def _direction(row) -> str:
    """'in' for an inflow, 'out' otherwise. Zero-amount rows are treated as
    outflows — they can't be income and shouldn't gain a free pass."""
    return "in" if (row.amount or 0.0) > 0 else "out"


def categorize_one(row, compiled: list[tuple[re.Pattern, str]]) -> Optional[str]:
    """Helper for use during sync — categorize a single in-memory row
    without committing. Caller is responsible for the session add."""
    text = " ".join([row.payee or "", row.description or ""]).strip()
    return categorize_text(text, compiled, direction=_direction(row))
