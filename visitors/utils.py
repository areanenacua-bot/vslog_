import re


def normalize_contact(value):
    """Ignore formatting and use the international form for Philippine mobiles."""
    digits = re.sub(r'\D', '', value)
    if len(digits) == 11 and digits.startswith('09'):
        digits = '63' + digits[1:]
    if len(digits) == 12 and digits.startswith('639'):
        return '+' + digits
    return ('+' if value.strip().startswith('+') else '') + digits
