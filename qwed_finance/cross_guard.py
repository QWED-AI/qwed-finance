"""
Cross-Guard Integration - Connect guards for comprehensive verification
Enables multi-layer verification (e.g., scan SWIFT message for sanctioned entities)
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import List, Optional, Dict, Any
from .compliance_guard import (
    ComplianceGuard,
    has_mixed_scripts,
    sanctions_match,
)
from .message_guard import MessageGuard, MessageType
from .query_guard import QueryGuard
from .models.receipt import VerificationReceipt, ReceiptGenerator, VerificationEngine, AuditLog
import re

@dataclass
class CrossGuardResult:
    """Result from cross-guard verification"""
    passed: bool
    guard_results: Dict[str, bool]
    violations: List[str]
    receipts: List[VerificationReceipt]
    screened_entities: List[str] = field(default_factory=list)
    #: True when a configured rule was deterministically breached (amount
    #: outside configured bounds, currency outside the allow-list) — a
    #: policy violation, distinct from structural defects (#67).
    policy_breach: bool = False
    

class CrossGuard:
    """
    Integrates multiple guards for comprehensive verification.
    
    Use Cases:
    - Scan SWIFT message content for sanctioned entities
    - Verify ISO 20022 message AND check compliance rules on values
    - Run SQL safety check AND verify query results against business rules
    """
    
    def __init__(self, sql_dialect: str = "postgres"):
        """
        Args:
            sql_dialect: The database that runs the queries given to
                ``verify_query_with_pii_protection``; see ``QueryGuard``.
        """
        self.compliance = ComplianceGuard()
        self.message = MessageGuard()
        self.query = QueryGuard(dialect=sql_dialect)
        self.audit_log = AuditLog()
    
    #: Guard name stamped on sanctions-screening receipts.
    _SANCTIONS_GUARD_NAME = "ComplianceGuard.sanctions_check"

    # ==================== SWIFT + Sanctions ====================
    
    def verify_swift_with_sanctions(
        self,
        mt_string: str,
        sanctions_list: List[str]
    ) -> CrossGuardResult:
        """
        Verify SWIFT MT message AND scan for sanctioned entities.
        
        This combines:
        1. MessageGuard - Validate MT format
        2. ComplianceGuard - Check names against sanctions list
        
        Args:
            mt_string: SWIFT MT message
            sanctions_list: List of sanctioned entity names
            
        Returns:
            CrossGuardResult with combined verification
        """
        violations = []
        guard_results = {}
        receipts = []

        # An absent sanctions list means unscreened: fail closed instead
        # of skipping the loop and approving (UCP parity).
        if not sanctions_list:
            violations.append(
                "SANCTIONS UNSCREENED: no sanctions list provided for screening"
            )
            guard_results["ComplianceGuard.sanctions"] = False

            unscreened_receipt = ReceiptGenerator.create_receipt(
                guard_name=self._SANCTIONS_GUARD_NAME,
                engine=VerificationEngine.REGEX,
                llm_output=mt_string,
                verified=False,
                violations=["No sanctions list provided; payment cannot be screened"],
                metadata={"sanctions_list_size": 0}
            )
            receipts.append(unscreened_receipt)
            self.audit_log.log(unscreened_receipt)

        # Step 1: Validate SWIFT format
        from .message_guard import SwiftMtType
        msg_result = self.message.verify_swift_mt(mt_string, SwiftMtType.MT103)
        guard_results["MessageGuard"] = msg_result.valid
        
        receipt1 = ReceiptGenerator.create_receipt(
            guard_name="MessageGuard.verify_swift_mt",
            engine=VerificationEngine.REGEX,
            llm_output=mt_string,
            verified=msg_result.valid,
            violations=msg_result.errors
        )
        receipts.append(receipt1)
        self.audit_log.log(receipt1)
        
        if not msg_result.valid:
            violations.extend(msg_result.errors)
        
        # Step 2: Extract entity names from MT message. Skipped entirely
        # when the list is absent: screening nothing must not produce
        # REVIEW noise next to the UNSCREENED verdict (UCP parity).
        entities = []
        name_set = set()
        if sanctions_list:
            entities = self._extract_entities_from_mt(mt_string)
            name_set = set(self._extract_name_entities(mt_string))

        # Step 3: Check each entity against sanctions list
        for entity in entities:
            if has_mixed_scripts(entity):
                # Unscreenable by substring logic: fail safe to review,
                # never clear (#76 residual).
                violations.append(
                    f"SANCTIONS REVIEW: '{entity}' mixes scripts and cannot be screened"
                )
                guard_results["ComplianceGuard.sanctions"] = False

                review_receipt = ReceiptGenerator.create_receipt(
                    guard_name=self._SANCTIONS_GUARD_NAME,
                    engine=VerificationEngine.REGEX,
                    llm_output=entity,
                    verified=False,
                    violations=[f"SANCTIONS REVIEW: '{entity}' requires manual script review"],
                    metadata={"sanctions_list_size": len(sanctions_list)}
                )
                receipts.append(review_receipt)
                self.audit_log.log(review_receipt)
                continue
            is_sanctioned = self._check_sanctions(
                entity, sanctions_list, allow_reverse=(entity in name_set)
            )
            
            if is_sanctioned:
                violations.append(f"SANCTIONS HIT: '{entity}' found in sanctions list")
                guard_results["ComplianceGuard.sanctions"] = False
                
                receipt2 = ReceiptGenerator.create_receipt(
                    guard_name=self._SANCTIONS_GUARD_NAME,
                    engine=VerificationEngine.REGEX,
                    llm_output=entity,
                    verified=False,
                    violations=[f"Entity '{entity}' is sanctioned"],
                    metadata={"sanctions_list_size": len(sanctions_list)}
                )
                receipts.append(receipt2)
                self.audit_log.log(receipt2)
        
        if "ComplianceGuard.sanctions" not in guard_results:
            guard_results["ComplianceGuard.sanctions"] = True
        
        passed = all(guard_results.values())

        return CrossGuardResult(
            passed=passed,
            guard_results=guard_results,
            violations=violations,
            receipts=receipts,
            screened_entities=entities
        )

    # Party/institution fields whose values name entities that must be
    # screened (MT103 party set incl. structured 50F/59F variants and
    # free-text 70/72 carriers). 58A is an MT202 field; when present in
    # an MT103 body it is still screened rather than trusted.
    _PARTY_FIELD_TAGS = frozenset({
        "50A", "50K", "50F", "50H",
        "51A",
        "52A", "52D",
        "53A", "54A", "55A",
        "56A", "56C", "56D",
        "57A", "57B", "57C", "57D",
        "58A", "58D",
        "59", "59A", "59F",
        "70", "72",
    })

    # One MT field block: `:TAG:` header plus all continuation lines up to
    # the next `:TAG:` header or end of message. Greedy tempered dot (not
    # a reluctant quantifier) with no top-level anchor alternation, so the
    # pattern is unambiguous to readers and static analysis alike.
    _FIELD_BLOCK_RE = re.compile(
        r"^:(?P<tag>\d{2}[A-Z]?):(?P<value>(?:(?!\r?\n:\d{2}[A-Z]?:)[\s\S])*)",
        re.MULTILINE,
    )

    def _extract_entities_from_mt(self, mt_string: str) -> List[str]:
        """Extract every screenable entity line from party field blocks.

        Returns one entry per non-empty line of EVERY occurrence of every
        party tag (findall semantics over full multi-line values), so a
        decoy tag planted in free text cannot blind the real beneficiary
        line and names on continuation lines are never skipped. Entries
        are deduplicated preserving order.
        """
        entities: List[str] = []
        if not isinstance(mt_string, str):
            return entities

        for tag, value in self._iter_party_blocks(mt_string):
            for text in self._content_lines(value):
                if text not in entities:
                    entities.append(text)
            # Structured blocks: also screen the stripped name components
            # and their joined form (see _extract_name_entities).
            for name in self._structured_names(tag, value):
                if name not in entities:
                    entities.append(name)

        return entities

    @staticmethod
    def _content_lines(value: str):
        """Yield stripped content lines, skipping blanks and trailers."""
        for line in value.splitlines():
            text = line.strip()
            # Skip block-4 trailers ("-}" or "-}{5:...}" framing):
            # message framing, not an entity.
            if not text or text.startswith("-}"):
                continue
            yield text

    # Party tags that identify (rather than describe) the party: their
    # name lines match bidirectionally. Narrative/free-text carriers
    # (70/72) match forward-only — a fragment there must never bless or
    # condemn via substring coincidence.
    _NAME_FIELD_TAGS = frozenset({
        "50A", "50K", "50F", "50H",
        "51A",
        "52A", "52D",
        "53A", "54A", "55A",
        "56A", "56C", "56D",
        "57A", "57B", "57C", "57D",
        "58A", "58D",
        "59", "59A", "59F",
    })

    def _iter_party_blocks(self, mt_string: str):
        """Yield (tag, value) for every party-tagged field block."""
        if not isinstance(mt_string, str):
            return
        for block in self._FIELD_BLOCK_RE.finditer(mt_string):
            tag = block.group("tag").upper()
            if tag in self._PARTY_FIELD_TAGS:
                yield tag, block.group("value")

    @staticmethod
    def _structured_names(tag: str, value: str) -> List[str]:
        """Stripped ``1/`` name components plus their joined form."""
        if tag not in ("50F", "59F"):
            return []
        parts = []
        for line in value.splitlines():
            match = re.match(r"^1/(.+)$", line.strip())
            if match and match.group(1).strip():
                parts.append(match.group(1).strip())
        if not parts:
            return []
        return parts + ([" ".join(parts)] if len(parts) > 1 else [])

    @staticmethod
    def _first_name_line(value: str) -> Optional[str]:
        """First content line that names (rather than accounts for) the party."""
        for text in CrossGuard._content_lines(value):
            if text.startswith("/"):
                continue
            return text
        return None

    def _extract_name_entities(self, mt_string: str) -> List[str]:
        """Entity strings that identify the party (not describe it).

        Structured ``1/`` name components (stripped, plus their joined
        form) and the first non-account content line of other party
        blocks. Only these match bidirectionally; every other screened
        line matches forward-only.
        """
        names: List[str] = []
        for tag, value in self._iter_party_blocks(mt_string):
            if tag in ("50F", "59F"):
                candidates = self._structured_names(tag, value)
            elif tag in ("70", "72"):
                continue
            else:
                first = self._first_name_line(value)
                candidates = [first] if first is not None else []
            for name in candidates:
                if name not in names:
                    names.append(name)
        return names
    
    def _check_sanctions(
        self,
        entity: str,
        sanctions_list: List[str],
        allow_reverse: bool = True,
    ) -> bool:
        """Check if entity matches any sanctioned name (fuzzy match).

        Shared normalized matcher (see compliance_guard.sanctions_match):
        NFKC/ignorable/punctuation folding on both sides, forward
        containment always, reverse and token-set equality only for
        name-provenance entities. Mixed-script names fail safe to manual
        review at the call site. Full name/address disambiguation and
        alias data are tracked in #76/#77/#78.
        """
        for sanctioned in sanctions_list:
            if sanctions_match(entity, sanctioned, allow_reverse=allow_reverse):
                return True
        return False
    
    # ==================== ISO 20022 + Business Rules ====================
    
    def verify_iso20022_with_rules(
        self,
        xml_string: str,
        business_rules: Dict[str, Any]
    ) -> CrossGuardResult:
        """
        Verify ISO 20022 XML AND check business rules on extracted values.
        
        Business rules example:
        {
            "max_amount": 1000000,
            "min_amount": 1,
            "allowed_currencies": ["USD", "EUR", "GBP"],
            "settlement_future_only": True
        }
        
        Args:
            xml_string: ISO 20022 XML message
            business_rules: Dictionary of business rule constraints
            
        Returns:
            CrossGuardResult
        """
        violations = []
        guard_results = {}
        receipts = []
        
        # Step 1: Validate XML structure
        msg_result = self.message.verify_iso20022_xml(xml_string, MessageType.PACS_008)
        guard_results["MessageGuard"] = msg_result.valid
        
        # Hash the whole document: a truncated llm_output left everything
        # past the cutoff — including the operative currency — outside the
        # receipt's input hash (#65).
        receipt1 = ReceiptGenerator.create_receipt(
            guard_name="MessageGuard.verify_iso20022_xml",
            engine=VerificationEngine.XML_SCHEMA,
            llm_output=xml_string,
            verified=msg_result.valid,
            violations=msg_result.errors
        )
        receipts.append(receipt1)
        
        if not msg_result.valid:
            violations.extend(msg_result.errors)
        
        # Step 2: Amount and currency rules (fail-closed agreement, #66;
        # operative-value evidence recorded on the business receipt, #65).
        rules_result = self.check_business_rules(xml_string, business_rules)
        violations.extend(rules_result.violations)
        guard_results.update(rules_result.guard_results)
        receipts.extend(rules_result.receipts)
        
        passed = all(guard_results.values())
        
        return CrossGuardResult(
            passed=passed,
            guard_results=guard_results,
            violations=violations,
            receipts=receipts,
            policy_breach=rules_result.policy_breach,
        )
    
    def check_business_rules(
        self,
        xml_string: str,
        business_rules: Dict[str, Any]
    ) -> CrossGuardResult:
        """Amount and currency rules over settlement values.

        Structure is validated by the caller — verify_iso20022_payment
        needs these verdicts without a second well-formedness pass (#67).
        The business receipt hashes the operative amount, the agreed
        currencies, and the configured rules, so a verdict is never keyed
        to a truncated document prefix (#65).

        policy_breach is set only for deterministic config breaches (an
        agreed value outside configured bounds, one agreed currency
        outside the allow-list); missing or disagreeing values are
        structural failures, never policy verdicts.
        """
        violations = []
        guard_results = {}
        
        occurrences = self._extract_xml_occurrences(xml_string)
        amount, amount_error = self._record_amount_verdicts(
            occurrences, business_rules, violations, guard_results
        )
        currencies, membership_failed = self._check_currency_agreement(
            occurrences, business_rules, violations, guard_results
        )
        policy_breach = self._policy_breach(
            amount, amount_error, membership_failed, business_rules
        )
        
        passed = all(guard_results.values())
        receipt = ReceiptGenerator.create_receipt(
            guard_name="CrossGuard.business_rules",
            engine=VerificationEngine.DECIMAL,
            llm_output=(
                f"amount="
                f"{amount if amount_error is None else amount_error}; "
                f"currencies={','.join(currencies)}; rules={business_rules}"
            ),
            verified=passed,
            computed_value=(
                f"amount={amount}" if amount_error is None else "unresolved"
            ),
            violations=violations,
            metadata={"currencies": currencies},
        )
        return CrossGuardResult(
            passed=passed,
            guard_results=guard_results,
            violations=violations,
            receipts=[receipt],
            policy_breach=policy_breach,
        )
    
    def _record_amount_verdicts(
        self, occurrences, business_rules, violations, guard_results
    ):
        """Resolve the agreed amount and record amount/bound verdicts.

        Returns (amount, amount_error); on an unresolved amount, every
        configured bound verdict is explicit False — consumers keying on
        max/min must never read a missing key as a pass.
        """
        amount, amount_error = self._resolve_agreed_amount(occurrences)
        if amount_error is not None:
            violations.append(amount_error)
            guard_results[self._CHECK_AMOUNT] = False
            for key, rule in (
                (self._CHECK_MAX, "max_amount"),
                (self._CHECK_MIN, "min_amount"),
            ):
                # A None bound means "no limit" — unconfigured, no verdict.
                if business_rules.get(rule) is not None:
                    guard_results[key] = False
            if business_rules.get("positive_amount"):
                guard_results[self._CHECK_POSITIVE] = False
            return None, amount_error
        guard_results[self._CHECK_AMOUNT] = True
        self._check_amount_bounds(
            amount, business_rules, violations, guard_results
        )
        return amount, None
    
    @staticmethod
    def _policy_breach(
        amount, amount_error, membership_failed, business_rules
    ) -> bool:
        """True only for deterministic config breaches.

        Structural precedence: an unresolved amount returns False first,
        so an unparseable amount is never a policy verdict even when a
        currency breach is also present — such documents route to manual
        review, not BLOCKED. The currency side reports membership failure
        explicitly so a missing-Ccy sibling can never reclassify a
        structural miss as a breach. A zero or negative agreed amount
        under a configured positive-amount rule is a deterministic
        breach (#88).
        """
        if amount_error is not None:
            return False
        if membership_failed:
            return True
        max_rule = business_rules.get("max_amount")
        min_rule = business_rules.get("min_amount")
        if business_rules.get("positive_amount") and amount <= 0:
            return True
        if max_rule is not None and amount > Decimal(str(max_rule)):
            return True
        if min_rule is not None and amount < Decimal(str(min_rule)):
            return True
        return False
    
    #: Guard-result keys for the ISO amount/currency agreement checks.
    _CHECK_AMOUNT = "BusinessRule.amount"
    _CHECK_MAX = "BusinessRule.max_amount"
    _CHECK_MIN = "BusinessRule.min_amount"
    _CHECK_POSITIVE = "BusinessRule.positive_amount"
    _CHECK_CCY = "BusinessRule.currency"

    #: Local name of the settlement-amount element and its currency
    #: attribute, matched in any namespace.
    _AMOUNT_LOCAL_NAME = "IntrBkSttlmAmt"
    _CCY_LOCAL_NAME = "Ccy"
    #: xs:decimal lexical form (ActiveCurrencyAndAmount): optional sign,
    #: digits, optional fraction. No exponent, grouping separators, or
    #: other Decimal-constructor extensions — any spelling a schema-valid
    #: parser would not read as the same number is unparseable here.
    _DECIMAL_LEXICAL_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")

    @staticmethod
    def _local_name(name: str) -> str:
        """Strip an ElementTree '{namespace}' qualifier."""
        return name.rsplit("}", 1)[-1]

    @classmethod
    def _parse_xml_tree(cls, xml: str):
        """Parse with defusedxml, keeping comments and PIs as nodes.

        Returns the root element, or None when the document cannot be
        parsed safely (malformed, DTD entities, unpaired surrogates).
        Comments and processing instructions are kept so that markup
        inside an amount element is visible and rejected, instead of
        being silently dropped by one parser and kept by another.
        """
        from xml.etree.ElementTree import TreeBuilder
        from defusedxml.ElementTree import DefusedXMLParser

        try:
            parser = DefusedXMLParser(
                target=TreeBuilder(insert_comments=True, insert_pis=True)
            )
            parser.feed(xml)
            return parser.close()
        except Exception:
            return None

    def _extract_xml_occurrences(self, xml: str):
        """Every IntrBkSttlmAmt element as (currencies, text-or-None).

        Values come from the parsed XML tree — the same document model
        MessageGuard validates and payment systems consume — never from
        raw-text pattern matching. A second, text-based view of the
        document can disagree with the tree (namespace prefixes outside
        a regex character class, decoys inside processing instructions)
        and let the rules judge a value no parser reads
        (GHSA-mrrj-6m2q-jch9).

        - Elements are matched by local name in any namespace; currency
          attributes likewise. Character references and CDATA are
          decoded by the parser exactly once.
        - An amount element with any child node (element, comment, PI)
          has mixed content whose reading differs between parsers: its
          text is None and it fails as unparseable.
        - Empty and self-closing elements yield empty text and fail
          parsing downstream — an occurrence with no amount is
          unverifiable, never agreement.
        - Non-string or unparseable input yields no occurrences, so every
          caller fails closed instead of raising (#88).
        """
        if not isinstance(xml, str):
            return []
        root = self._parse_xml_tree(xml)
        if root is None:
            return []
        occurrences = []
        for element in root.iter():
            if not isinstance(element.tag, str):
                continue  # comment / processing-instruction node
            if self._local_name(element.tag) != self._AMOUNT_LOCAL_NAME:
                continue
            currencies = frozenset(
                value
                for name, value in element.attrib.items()
                if self._local_name(name) == self._CCY_LOCAL_NAME
            )
            text = None if len(element) else (element.text or "")
            occurrences.append((currencies, text))
        return occurrences

    @classmethod
    def _parse_amount_text(cls, raw: Optional[str]) -> Optional[Decimal]:
        """Parse one amount to an exact Decimal, or None.

        Decimal (not float) comparison: distinct large monetary values
        can collapse to one binary float and falsely agree. The text must
        be a plain xs:decimal — exponents, grouping separators and other
        spellings are rejected rather than reinterpreted, so the rules
        judge only a value every consumer reads identically. Character
        references were already decoded by the XML parser; decoding again
        would let an escaped reference become a different number.
        """
        if raw is None:
            return None
        text = raw.strip()
        if not cls._DECIMAL_LEXICAL_RE.fullmatch(text):
            return None
        try:
            value = Decimal(text)
        except InvalidOperation:
            return None
        return value if value.is_finite() else None

    def _resolve_agreed_amount(self, occurrences):
        """Agreed IntrBkSttlmAmt across all extracted occurrences, or an error.

        Returns (Decimal, None) on agreement, (None, violation-message)
        for missing/unparseable/non-finite/disagreeing amounts.
        """
        raw_amounts = [
            text for _, text in occurrences
        ]
        if not raw_amounts:
            return None, "Missing IntrBkSttlmAmt: amount cannot be verified"
        parsed = [self._parse_amount_text(raw) for raw in raw_amounts]
        if any(value is None for value in parsed) or len(set(parsed)) != 1:
            return None, (
                "Ambiguous IntrBkSttlmAmt amounts: every occurrence must "
                "parse to one finite agreed value"
            )
        return parsed[0], None

    def _check_amount_bounds(self, amount, business_rules, violations, guard_results) -> None:
        """Apply configured max/min/positive checks to an agreed amount.

        Guard keys are recorded only for configured rules: an unconfigured
        bound must stay absent, never read as a passed check. A None bound
        means "no limit" and is skipped instead of crashing the Decimal
        conversion (#88).
        """
        max_rule = business_rules.get("max_amount")
        min_rule = business_rules.get("min_amount")
        positive_rule = business_rules.get("positive_amount")
        if max_rule is None and min_rule is None and not positive_rule:
            return

        if positive_rule:
            if amount <= 0:
                violations.append("Amount must be positive")
                guard_results[self._CHECK_POSITIVE] = False
            else:
                guard_results[self._CHECK_POSITIVE] = True

        if max_rule is not None:
            if amount > Decimal(str(max_rule)):
                violations.append(
                    f"Amount {amount} exceeds max {max_rule}"
                )
                guard_results[self._CHECK_MAX] = False
            else:
                guard_results[self._CHECK_MAX] = True

        if min_rule is not None:
            if amount < Decimal(str(min_rule)):
                violations.append(
                    f"Amount {amount} below min {min_rule}"
                )
                guard_results[self._CHECK_MIN] = False
            else:
                guard_results[self._CHECK_MIN] = True

    def _check_currency_agreement(
        self, occurrences, business_rules, violations, guard_results
    ):
        """Require one agreed currency when the rule is configured.

        Each occurrence contributes at most one currency: agreeing
        duplicate attributes collapse, while two disagreeing Ccy
        attributes on one element conflict instead of letting attribute
        order decide the verdict. A missing currency with a configured
        allow-list fails closed instead of silently skipping.

        Returns (currencies-found-sorted, membership-failed): the breach
        flag is True only when one agreed present currency sits outside
        the allow-list. Conflicting, missing, or disagreeing occurrences
        are structural failures and must never classify as policy (#88).
        """
        currencies, missing, conflicting = self._collect_currencies(occurrences)
        found = sorted(currencies)
        if "allowed_currencies" not in business_rules:
            return found, False
        membership_failed = self._enforce_currency_allow_list(
            found, missing, conflicting, business_rules, violations, guard_results
        )
        return found, membership_failed

    @classmethod
    def _collect_currencies(cls, occurrences):
        """Collect one agreed currency per occurrence.

        An occurrence whose Ccy attributes disagree (e.g. ns0:Ccy="USD"
        alongside Ccy="RUB") is flagged as conflicting rather than
        choosing by attribute order — the first match could be the
        disallowed one (#88). Returns (currencies, missing, conflicting).
        """
        currencies = set()
        missing = False
        conflicting = False
        for values, _text in occurrences:
            # Values are the parsed attributes whose local name is Ccy:
            # a decoy inside another attribute's value, or an attribute
            # such as NotCcy, never reads as the currency.
            if not values:
                # An occurrence without Ccy must fail: otherwise one
                # compliant currency masks a currency-less sibling.
                missing = True
            else:
                if len(values) > 1:
                    # The conflict drives the verdict, but every value
                    # stays in the evidence: receipts must show which
                    # currencies caused the check to fail, or distinct
                    # conflicts share one business-receipt hash (#88).
                    conflicting = True
                currencies.update(values)
        return currencies, missing, conflicting

    def _enforce_currency_allow_list(
        self, found, missing, conflicting, business_rules, violations, guard_results
    ) -> bool:
        """Record the currency verdict; True only for a membership breach.

        Early returns keep every structural failure path flat —
        conflict, absence, missing, and disagreement all return False
        before the deterministic membership check (#88).
        """
        allowed = business_rules["allowed_currencies"] or []
        if conflicting:
            violations.append(
                "Conflicting currency attributes on one "
                "IntrBkSttlmAmt occurrence"
            )
            guard_results[self._CHECK_CCY] = False
            return False
        if missing:
            violations.append(
                "Currency missing on an IntrBkSttlmAmt occurrence"
            )
            guard_results[self._CHECK_CCY] = False
            return False
        if not found:
            # Zero occurrences: nothing to disagree about — report the
            # absence, not a fabricated disagreement (#88).
            violations.append(
                "Missing IntrBkSttlmAmt: no occurrence to verify currency"
            )
            guard_results[self._CHECK_CCY] = False
            return False
        if len(found) != 1:
            violations.append(
                "Currency must agree across IntrBkSttlmAmt occurrences"
            )
            guard_results[self._CHECK_CCY] = False
            return False
        if found[0] not in allowed:
            violations.append(
                f"Currency {found[0]} not in allowed list"
            )
            guard_results[self._CHECK_CCY] = False
            return True
        guard_results[self._CHECK_CCY] = True
        return False

    def _extract_xml_value(self, xml: str, element: str) -> Optional[float]:
        """Extract numeric value from XML element"""
        pattern = rf'<{element}[^>]*>([^<]+)</{element}>'
        match = re.search(pattern, xml)
        if match:
            try:
                return float(match.group(1).replace(",", ""))
            except ValueError:
                return None
        return None
    
    def _extract_xml_attribute(self, xml: str, element: str, attr: str) -> Optional[str]:
        """Extract attribute value from XML element"""
        pattern = rf'<{element}[^>]*{attr}="([^"]+)"'
        match = re.search(pattern, xml)
        return match.group(1) if match else None
    
    # ==================== SQL + Table Access + Compliance ====================
    
    def verify_query_with_pii_protection(
        self,
        sql_query: str,
        allowed_tables: List[str],
        pii_columns: List[str]
    ) -> CrossGuardResult:
        """
        Full SQL verification with table access AND PII protection.
        
        Args:
            sql_query: SQL query to verify
            allowed_tables: List of tables the AI can access; an empty list
                allows none
            pii_columns: List of PII columns that must be blocked
            
        Returns:
            CrossGuardResult

        Raises:
            ValueError: if allowed_tables or pii_columns is None or one string
        """
        if allowed_tables is None:
            # To QueryGuard, None means every table.
            raise ValueError("allowed_tables must be a list of names, not None")
        violations = []
        guard_results = {}
        receipts = []
        
        # Step 1: Read-only safety
        readonly_result = self.query.verify_readonly_safety(sql_query)
        guard_results["QueryGuard.readonly"] = readonly_result.safe
        
        receipt1 = ReceiptGenerator.create_receipt(
            guard_name="QueryGuard.verify_readonly_safety",
            engine=VerificationEngine.SQLGLOT,
            llm_output=sql_query,
            verified=readonly_result.safe,
            violations=readonly_result.violations
        )
        receipts.append(receipt1)
        
        if not readonly_result.safe:
            violations.extend(readonly_result.violations)
        
        # Step 2: Table access
        table_result = self.query.verify_table_access(sql_query, allowed_tables)
        guard_results["QueryGuard.table_access"] = table_result.safe
        
        if not table_result.safe:
            violations.extend(v for v in table_result.violations if v not in violations)
        
        # Step 3: PII column protection
        column_result = self.query.verify_column_access(sql_query, pii_columns)
        guard_results["QueryGuard.pii_protection"] = column_result.safe
        
        if not column_result.safe:
            violations.extend(v for v in column_result.violations if v not in violations)
        
        passed = all(guard_results.values())
        
        return CrossGuardResult(
            passed=passed,
            guard_results=guard_results,
            violations=violations,
            receipts=receipts
        )
