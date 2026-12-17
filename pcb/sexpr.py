"""KiCad S-expression 읽기/쓰기 (스키매틱 생성기용 최소 구현)."""
import re

_TOK = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+')


class Q(str):
    """따옴표로 감싸서 쓸 문자열."""


def parse(text: str):
    stack = [[]]
    for t in _TOK.findall(text):
        if t == "(":
            stack.append([])
        elif t == ")":
            x = stack.pop()
            stack[-1].append(x)
        elif t.startswith('"'):
            stack[-1].append(Q(re.sub(r"\\(.)", lambda m: "\n" if m[1] == "n" else m[1], t[1:-1])))
        else:
            stack[-1].append(t)
    return stack[0][0]


def _atom(x) -> str:
    if isinstance(x, Q):
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, float):
        s = f"{x:.4f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    return str(x)


def dump(node, indent=0) -> str:
    if not isinstance(node, list):
        return _atom(node)
    pad = "\t" * indent
    simple = all(not isinstance(c, list) for c in node)
    if simple or (len(node) <= 4 and all(not isinstance(c, list) or
                                         all(not isinstance(d, list) for d in c) for c in node)
                  and len(_flat(node)) < 90):
        return "(" + " ".join(dump(c) if isinstance(c, list) else _atom(c) for c in node) + ")"
    head = []
    rest = []
    for c in node:
        (rest if isinstance(c, list) or rest else head).append(c)
    out = "(" + " ".join(_atom(h) for h in head)
    for c in rest:
        out += "\n" + pad + "\t" + dump(c, indent + 1)
    return out + "\n" + pad + ")"


def _flat(node) -> str:
    if not isinstance(node, list):
        return _atom(node)
    return "(" + " ".join(_flat(c) for c in node) + ")"


def find(node, key):
    for c in node:
        if isinstance(c, list) and c and c[0] == key:
            return c
    return None


def find_all(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]
