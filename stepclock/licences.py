"""Data that may be used for research and not in anything you sell."""

NOT_FOR_SALE = {
    "IMPACT": "CC BY-NC-SA 4.0",
    "Assembly101": "CC BY-NC 4.0",
    "Arete captions": "CC BY-NC 4.0",
}


def check_release(trained_on: list[str]):
    """Call this before weights leave the laptop. Every saved step model lists its data."""
    for used in trained_on:
        for name, licence in NOT_FOR_SALE.items():
            if name.lower() in used.lower():
                raise ValueError(f"these weights learned from {name}, which is {licence}: "
                                 "research only, not for a release")
