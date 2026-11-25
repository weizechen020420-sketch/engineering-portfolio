"""Fixtures and the CLINC150 adapter for the selective routing benchmark."""

from dataclasses import dataclass
import json
import re
from collections import Counter


OOS = "out_of_scope"
SPLITS = ("train", "validation", "test")
CLINC_KEYS = {
    "train": ("train", "oos_train"),
    "validation": ("val", "oos_val"),
    "test": ("test", "oos_test"),
}


@dataclass(frozen=True)
class Ticket:
    id: str
    split: str
    label: str
    group: str
    slice: str
    text: str


def words(text):
    return re.findall(r"[a-z0-9]+", text.casefold())


def normalized(text):
    return " ".join(words(text))


# Each line is a separate scenario. Variants belong to the same group.
# Vary business context instead of adding an order number to an identical line.
SCENARIOS = {
    "damaged_item": (
        (
            "The {item} arrived shattered and the carton was dented.",
            "I opened the delivery and the {item} had a broken corner.",
            "My new {item} was cracked straight out of the box.",
            "The {item} was damaged in transit. What photos do you need?",
            "The packaging was wet and the {item} inside was ruined.",
            "The hinge on the {item} snapped before I even took it out.",
        ),
        (
            "Could you replace my {item}? The courier delivered it with a smashed lid.",
            "The box looked fine but there is a split across the {item}.",
            "Part of the {item} got crushed under the other items in the shipment.",
        ),
        (
            "The {item} turned up in pieces. I can send a picture of the damage.",
            "There is a deep gouge on the {item} I just unpacked.",
            "The tracking says delivered and the {item} is broken, so I can't use it.",
        ),
    ),
    "duplicate_charge": (
        (
            "I was billed twice for the same {item}.",
            "My bank shows two identical posted charges for one {item}.",
            "There are two completed payments for order {code}.",
            "Checkout charged my card a second time for the {item}.",
            "I only paid once, but the statement has a duplicate charge for {code}.",
            "The payment appears twice on my statement for a single {item}.",
        ),
        (
            "Both charges have settled for {code}, although I placed one order.",
            "Two debits cleared for the {item}. These aren't pending holds.",
            "My statement lists the exact same purchase twice under {code}.",
        ),
        (
            "Why did the price of the {item} come out of my account two times?",
            "Only one {item} was ordered, but my posted balance dropped twice.",
            "I have the receipt for {code}; the issue is the second card charge.",
        ),
    ),
    "invoice_copy": (
        (
            "Email me a copy of the invoice for the {item}.",
            "Could you send a PDF receipt for order {code}?",
            "Where can I download the invoice for my {item}?",
            "I need the purchase receipt for {code} for an expense report.",
            "The payment is fine. I just need an invoice for the {item}.",
            "Please resend the original billing document for order {code}.",
        ),
        (
            "Can I get a tax invoice for the {item} I bought?",
            "My finance team needs a PDF of the bill for {code}.",
            "The invoice attachment for the {item} is missing from the email.",
        ),
        (
            "Could you reissue the proof of purchase for order {code}?",
            "This is for an expense claim. Where is the {item} receipt?",
            "The parcel arrived. I still need the official invoice for {code}.",
        ),
    ),
    "late_delivery": (
        (
            "My {item} missed its estimated delivery date.",
            "The parcel for {code} is still in transit after the promised day.",
            "Tracking hasn't moved and the {item} is due already.",
            "When will the courier deliver the overdue shipment {code}?",
            "I still don't have my {item} even though the delivery window passed.",
            "The package for {code} has been stuck at the depot all week.",
        ),
        (
            "The promised date for the {item} was yesterday and there is no parcel.",
            "What is the updated arrival estimate for the stalled shipment {code}?",
            "The delivery map stopped updating before my {item} was due.",
        ),
        (
            "The {item} was meant to come by Friday and never showed up.",
            "Nobody has scanned order {code} since last week. Where has it got to?",
            "My card was charged correctly. The {item} I paid for hasn't arrived.",
        ),
    ),
    "refund_status": (
        (
            "When will the approved refund for the {item} reach my card?",
            "You confirmed a refund for {code} but it hasn't posted.",
            "The refund has not appeared in my bank account for the {item}.",
            "Can you trace the credit you issued for order {code}?",
            "I returned the {item} and the refund still says pending.",
            "The site claims the money was returned for {code}; I cannot see it.",
        ),
        (
            "It has been several days since the {item} refund confirmation.",
            "How long does the refund credit take for order {code}?",
            "The return was processed, but my card has no refund for the {item}.",
        ),
        (
            "Can you check where my money back for {code} went?",
            "The {item} is already with you. My balance still hasn't recovered.",
            "I have an invoice for {code}; I'm chasing the promised credit, which is missing.",
        ),
    ),
    "return_label": (
        (
            "Send me a shipping label to return the {item}.",
            "I need a printable returns label for order {code}.",
            "Where is the postage label to send the {item} back?",
            "The return QR code for {code} never arrived.",
            "I opened a return for my {item} but can't find the parcel label.",
            "Please issue a new return label for order {code}.",
        ),
        (
            "Can you resend the prepaid label for the {item} I'm returning?",
            "The drop-off clerk needs a barcode for return order {code}.",
            "The mailing label file for the {item} will not print.",
        ),
        (
            "What do I stick on the box when I ship {code} back?",
            "I have the {item} ready to post but never got the return sticker.",
            "The tracking number for {code} works. It's the prepaid return slip I need.",
        ),
    ),
    "password_reset": (
        (
            "My password reset email has not arrived for {device}.",
            "I forgot the account password and want to reset it.",
            "The reset link expired before I could open it on {device}.",
            "I can't sign in because I've forgotten my password.",
            "Can I get a new reset link to sign in from {device}?",
            "The forgot-password page won't send my reset message.",
        ),
        (
            "I need to change a forgotten password using my {device}.",
            "The email that should let me choose a new password went nowhere.",
            "I can open the site on {device}, but I lost my password.",
        ),
        (
            "I got locked outside my account after forgetting the passphrase on {device}.",
            "How do I regain access when I no longer remember the sign-in phrase?",
            "I can see old orders on {device} but the password reset email is missing.",
        ),
    ),
    "sync_error": (
        (
            "The app won't sync my account data to {device}.",
            "The order list is different on my laptop and {device}.",
            "Updates made on {device} never appear on the website.",
            "The app freezes while it is syncing to {device}.",
            "Sync fails on {device} with an error even after I log in.",
            "My saved settings are not syncing across devices.",
        ),
        (
            "My changes don't carry over from the website to {device}.",
            "I refresh the app on {device} and sync never completes.",
            "I can sign in, but the order display on {device} is out of date.",
        ),
        (
            "The settings I saved won't propagate to {device}.",
            "The browser shows new orders but {device} is stuck on yesterday.",
            "Login works. The problem is the stalled sync on {device}.",
        ),
    ),
}


UNSUPPORTED = {
    "validation": (
        ("near_oos", "What is the delivery fee before I order a {item}?"),
        ("near_oos", "Can I pay for the {item} in monthly installments?"),
        ("near_oos", "Do returned {item} units go back on sale?"),
        ("near_oos", "I want to change the delivery address for {code}."),
        ("ambiguous", "Invoice, shipment, payment. Please help with {code}."),
        ("ambiguous", "I need a return label and a copy of the receipt for my {item}."),
        ("far_oos", "Is the maritime museum open on public holidays?"),
        ("far_oos", "How do I season a cast iron skillet?"),
        ("far_oos", "Explain the offside rule in ice hockey."),
    ),
    "test": (
        ("near_oos", "Can you quote expedited shipping for a {item} I haven't ordered?"),
        ("near_oos", "There is a pending bank hold for order {code}; how do authorizations work?"),
        ("near_oos", "Can I use a different payment method to buy a {item}?"),
        ("near_oos", "How much do you charge to gift wrap a {item}?"),
        ("near_oos", "How can I opt out of receipts and delivery emails?"),
        ("near_oos", "Does the {item} come with a warranty after two years?"),
        ("ambiguous", "Please check the {item}. We spoke about the charge and the courier."),
        ("ambiguous", "The {item} is damaged and I need a tax invoice. Both are urgent."),
        ("ambiguous", "Can somebody take a look at {code}? I can't say which screen."),
        ("far_oos", "What time does the ferry leave for the north island?"),
        ("far_oos", "Write a thank-you note for our school orchestra."),
        ("far_oos", "Is it legal to keep bees in a city garden?"),
        ("far_oos", "Explain why tides are different from waves."),
    ),
}

SLOT_VALUES = {
    "train": (
        {"item": "desk lamp", "code": "O-1408", "device": "phone"},
        {"item": "pillbox", "code": "O-1491", "device": "tablet"},
    ),
    "validation": (
        {"item": "speaker", "code": "O-2380", "device": "work laptop"},
        {"item": "mug", "code": "O-2418", "device": "desktop"},
    ),
    "test": (
        {"item": "clock", "code": "O-3202", "device": "mobile"},
        {"item": "picture frame", "code": "O-3347", "device": "notebook"},
    ),
}


def variants(template, split):
    """Retain one row when slots do not change the query."""
    return list(dict.fromkeys(template.format(**slots) for slots in SLOT_VALUES[split]))


def offline_fixture():
    rows = []
    for label, split_templates in SCENARIOS.items():
        for split, templates in zip(SPLITS, split_templates):
            for index, template in enumerate(templates, start=1):
                group = f"{split}/{label}/{index:02d}"
                tag = "cross_mention" if split == "test" and index == 3 else "in_scope"
                rows.extend(
                    Ticket(f"{group}/{variant}", split, label, group, tag, text)
                    for variant, text in enumerate(variants(template, split), start=1)
                )
    for split, scenarios in UNSUPPORTED.items():
        for index, (tag, template) in enumerate(scenarios, start=1):
            group = f"{split}/unsupported/{index:02d}"
            rows.extend(
                Ticket(f"{group}/{variant}", split, OOS, group, tag, text)
                for variant, text in enumerate(variants(template, split), start=1)
            )
    return rows, {
        "source": "authored scenario fixtures",
        "split_policy": "templates and slot values vary by split",
        "removed_normalized_overlap": {},
    }


def clinc_benchmark(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for split, keys in CLINC_KEYS.items():
        for key in keys:
            for index, (text, label) in enumerate(raw[key], start=1):
                label = OOS if key.startswith("oos_") else label
                tag = "benchmark_oos" if label == OOS else "in_scope"
                group = f"{key}/{index:05d}"
                rows.append(Ticket(group, split, label, group, tag, text))
    # Keep earlier examples out of evaluation whenever an identical normalized
    # utterance reappears. Preserve the official test split.
    dropped = Counter()
    for split in reversed(SPLITS):
        future_texts = {normalized(row.text) for row in rows if SPLITS.index(row.split) > SPLITS.index(split)}
        kept = [row for row in rows if row.split != split or normalized(row.text) not in future_texts]
        dropped[split] = len(rows) - len(kept)
        rows = kept
    return rows, {
        "source": "CLINC150 data_full.json",
        "split_policy": "official test retained; exact normalized overlap removed from earlier splits",
        "removed_normalized_overlap": dict(sorted(dropped.items())),
    }
