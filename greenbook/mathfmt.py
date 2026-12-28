import re
SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")

def tidy(t: str) -> str:
    s = t
    for _ in range(3):
        s = re.sub(r"\((x|t|n) - \(-(\d+(?:\.\d+)?)\)\)", r"(\1 + \2)", s)
        s = re.sub(r"\((x|t|n) - \((\d+(?:\.\d+)?)\)\)", r"(\1 - \2)", s)
        s = re.sub(r"\((x|t|n) \+ \(-(\d+(?:\.\d+)?)\)\)", r"(\1 - \2)", s)
        s = re.sub(r"\((x|t|n) \+ \((\d+(?:\.\d+)?)\)\)", r"(\1 + \2)", s)
        s = re.sub(r"\((x|t|n) [+-] \(?0\)?\)", r"\1", s)
        s = re.sub(r"\((x|t|n) \+ -(\d)", r"(\1 - \2", s)
        s = re.sub(r"\((x|t|n) - -(\d)", r"(\1 + \2", s)
        s = re.sub(r" [+-] \(0\)(?=[a-z]?)(?![\d.])[a-z]?", "", s)          # + (0) or + (0)x
        s = re.sub(r" \+ \(-(\d+(?:\.\d+)?)\)", r" - \1", s)
        s = re.sub(r" - \(-(\d+(?:\.\d+)?)\)", r" + \1", s)
        s = re.sub(r" ([+-]) \((\d+(?:\.\d+)?)\)", r" \1 \2", s)
        s = re.sub(r" \+ -(\d)", r" - \1", s)
        s = re.sub(r" - -(\d)", r" + \1", s)
        s = re.sub(r"= \((-?\d+(?:\.\d+)?)\)(?![\d(²³])", r"= \1", s)
    s = re.sub(r"(?<![\d.\w])1(?=[a-z(](?!\w{2}))", "", s)                     # 1x -> x, 1(x -> (x
    s = re.sub(r"(\d)\(x\)", r"\1x", s)
    s = re.sub(r"(?<![\w.])0x [+-] ", "", s)
    s = re.sub(r"\^(\d+)", lambda m: m.group(1).translate(SUP), s)
    s = re.sub(r"(?<=[a-z²³]) [+-] 0(?![\d.])(?=[ ,.)]|$)", "", s)            # x + 0 -> x
    s = re.sub(r"  +", " ", s)
    return s
