"""CDP DOM.describeNode(pierce=True) Shadow Root & Iframe Tree Inspector."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class PiercedDOMNode:
    backend_node_id: int
    node_name: str
    attributes: Dict[str, str]
    text_content: str
    composed_path: str
    in_shadow_root: bool = False
    shadow_mode: str = "none"
    in_iframe: bool = False


class CDPShadowAndIframePiercer:
    """Flattens CDP DOM.describeNode(pierce=True) trees across shadow roots and iframes."""

    @staticmethod
    def build_cdp_describe_command(depth: int = -1) -> Dict[str, Any]:
        return {
            "method": "DOM.describeNode",
            "params": {"depth": int(depth), "pierce": True},
        }

    @staticmethod
    def _parse_attrs(raw_attrs: Optional[List[Any]]) -> Dict[str, str]:
        if not raw_attrs:
            return {}
        out: Dict[str, str] = {}
        for i in range(0, len(raw_attrs) - 1, 2):
            out[str(raw_attrs[i])] = str(raw_attrs[i + 1])
        return out

    @classmethod
    def _collect_descendant_text(cls, element: Dict[str, Any]) -> str:
        """Aggregate text nodes recursively inside regular child elements (stopping at shadow roots/iframes)."""
        parts: List[str] = []
        for ch in element.get("children") or []:
            nt = int(ch.get("nodeType", 0))
            if nt == 3 and ch.get("nodeValue"):
                val = str(ch["nodeValue"]).strip()
                if val:
                    parts.append(val)
            elif nt == 1:
                sub = cls._collect_descendant_text(ch)
                if sub:
                    parts.append(sub)
        return " ".join(parts)

    def flatten_cdp_tree(self, root_node: Dict[str, Any]) -> List[PiercedDOMNode]:
        results: List[PiercedDOMNode] = []

        def _walk(
            node: Dict[str, Any],
            path_prefix: str,
            in_shadow: bool,
            shadow_mode: str,
            in_frame: bool,
        ) -> None:
            node_type = int(node.get("nodeType", 1))
            node_name = str(node.get("localName") or node.get("nodeName") or "").lower()
            attrs = self._parse_attrs(node.get("attributes"))
            cur_path = f"{path_prefix}/{node_name}" if node_name else path_prefix

            if node_type == 1 and node_name:
                results.append(
                    PiercedDOMNode(
                        backend_node_id=int(node.get("backendNodeId", 0)),
                        node_name=node_name,
                        attributes=attrs,
                        text_content=self._collect_descendant_text(node),
                        composed_path=cur_path,
                        in_shadow_root=in_shadow,
                        shadow_mode=shadow_mode,
                        in_iframe=in_frame,
                    )
                )

            for ch in node.get("children") or []:
                _walk(ch, cur_path, in_shadow, shadow_mode, in_frame)

            for sr in node.get("shadowRoots") or []:
                sr_mode = str(sr.get("shadowRootType", "closed")).lower()
                sr_path = f"{cur_path}::shadow({sr_mode})"
                for sr_child in sr.get("children") or []:
                    _walk(sr_child, sr_path, True, sr_mode, in_frame)

            content_doc = node.get("contentDocument")
            if isinstance(content_doc, dict):
                frame_path = f"{cur_path}::iframe"
                _walk(content_doc, frame_path, in_shadow, shadow_mode, True)

        _walk(root_node, "", False, "none", False)
        return results

    def query_pierced_nodes(
        self,
        root_node: Dict[str, Any],
        *,
        tag: Optional[str] = None,
        attr_key: Optional[str] = None,
        attr_val: Optional[str] = None,
        text_contains: Optional[str] = None,
    ) -> List[PiercedDOMNode]:
        nodes = self.flatten_cdp_tree(root_node)
        matched: List[PiercedDOMNode] = []
        for n in nodes:
            if tag and n.node_name != tag.lower():
                continue
            if attr_key and n.attributes.get(attr_key) != attr_val:
                continue
            if text_contains and text_contains.lower() not in n.text_content.lower():
                continue
            matched.append(n)
        return matched

