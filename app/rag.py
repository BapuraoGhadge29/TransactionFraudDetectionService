import re
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parent.parent / "knowledge_base" / "rules.md"


def load_knowledge_base():
    text = RULES_PATH.read_text(encoding="utf-8")
    sections = re.split(r"^## ", text, flags=re.MULTILINE)[1:]
    rules = {}
    for section in sections:
        lines = section.strip().splitlines()
        rule_id = lines[0].strip()
        rules[rule_id] = "\n".join(lines[1:]).strip()
    return rules


class RuleRAG:
    def __init__(self):
        self.rules = load_knowledge_base()

    def retrieve(self, rule_ids: list[str]):
        return [
            {"rule_id": rule_id,
             "name": rule_id.replace("RULE_", "").replace("_", " ").title(),
             "explanation": self.rules.get(rule_id, "No knowledge-base entry found.")}
            for rule_id in rule_ids
            if rule_id in self.rules
        ]
