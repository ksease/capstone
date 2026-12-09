import unicodedata


def normalize_response(response):
    """Normalize formatting for grouping while preserving meaningful symbols."""
    if response is None:
        return ""

    response = unicodedata.normalize("NFKD", response).casefold()
    response = unicodedata.normalize("NFKD", response)
    characters = []
    for character in response:
        category = unicodedata.category(character)
        if category == "Mn":
            continue
        if category == "Pd":
            characters.append(" ")
        elif category.startswith("P") and character != "#":
            continue
        else:
            characters.append(character)
    return " ".join("".join(characters).split())
