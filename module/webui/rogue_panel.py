"""肉鸽选卡、删卡和事件记录的 WebUI 面板。"""

import hmac
import json
import threading
from functools import partial

from filelock import Timeout
from pywebio.output import put_buttons, put_collapse, put_html, put_text, toast, use_scope
from pywebio.pin import pin, pin_on_change
from starlette.responses import JSONResponse

import module.webui.lang as lang
from module.chaoszero.rogue import events as rogue_events, spark_catalog as rogue_cards
from module.config.deep import deep_get
from module.logger import logger
from module.webui.lang import t
from module.webui.rogue_settings import (
    ROGUE_CIRCLED_INDEX, ROGUE_SLOT_MEMBER_ARGS, ROGUE_SPARK_CUSTOM_OPTION,
)
from module.webui.widgets import put_arg_select


class RogueSettingsPanel:
    """使用 AlasGUI 的配置实例、修改队列与当前面板状态。"""

    @staticmethod
    def _rogue_character_options():
        chars, _ = rogue_cards.spark_catalog()
        ordered = sorted(chars, key=lambda entry: (rogue_cards.character_name(entry, lang.LANG), entry["id"]))
        options = [""] + [entry["id"] for entry in ordered]
        labels = [t("Gui.Rogue.Unselected")] + [rogue_cards.character_name(entry, lang.LANG) for entry in ordered]
        return options, labels

    def _get_rogue_picker_lock(self):
        lock = getattr(self, "_rogue_picker_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._rogue_picker_lock = lock
        return lock

    def _rogue_pin_or_config(self, config, arg_name: str, default: str = "") -> str:
        if arg_name in self._rogue_hidden_values:
            return self._rogue_hidden_values[arg_name]
        pin_name = f"ChaoszeroRogue_ChaoszeroRogue_{arg_name}"
        try:
            value = pin[pin_name]
            if value is not None:
                return str(value)
        except Exception:
            pass
        if config is None:
            config = self.alas_config.read_file(self.alas_name)
        return str(deep_get(config, ["ChaoszeroRogue", "ChaoszeroRogue", arg_name], default) or "")

    def _rogue_selected_slots(self, config=None):
        chars, _ = rogue_cards.spark_catalog()
        char_map = {entry["id"]: entry for entry in chars}
        selected, seen_chars = [], set()
        for slot_idx, (slot_arg, label_key) in enumerate(zip(ROGUE_SLOT_MEMBER_ARGS, ("Slot1", "Slot2", "Slot3")), 1):
            cid = rogue_cards.resolve_character_id(self._rogue_pin_or_config(config, slot_arg, ""))
            if cid and cid in char_map and cid not in seen_chars:
                seen_chars.add(cid)
                selected.append((slot_idx, t(f"Gui.Rogue.{label_key}"), cid, rogue_cards.character_name(char_map[cid], lang.LANG)))
        return selected

    def _rogue_remove_slot(self, config=None) -> int:
        raw = self._rogue_pin_or_config(config, "RogueRemoveMember", "1").strip()
        try:
            slot = int(raw)
        except (TypeError, ValueError):
            slot = 1
        return slot if slot in (1, 2, 3) else 1

    def _render_rogue_pickers(self, config=None) -> None:
        with self._get_rogue_picker_lock():
            self._render_rogue_spark_picker(config)
            self._render_rogue_remove_picker(config)

    def _render_rogue_spark_picker(self, config=None) -> None:
        if not self._rogue_spark_active:
            return
        with self._get_rogue_picker_lock():
            _, by_char = rogue_cards.spark_catalog()
            spark_text = self._rogue_pin_or_config(config, "RogueSparkFilter", "")
            god_text = self._rogue_pin_or_config(config, "RogueGodSparkFilter", "")
            rules = rogue_cards.parse_spark_filter(spark_text)
            god_rules = rogue_cards.parse_god_spark_filter(god_text)
            norm_rules = {rogue_cards.normalize(k): v for k, v in rules.items()}
            norm_god_rules = {rogue_cards.normalize(k): v for k, v in god_rules.items()}
            selected = [item for item in self._rogue_selected_slots(config) if item[2] in by_char]
            targets = {}

            with use_scope("rogue_spark_picker", clear=True):
                put_text(t("Gui.Rogue.SparkPickerTitle")).style("--arg-title--")
                if not selected:
                    put_text(t("Gui.Rogue.SparkPickerEmpty")).style("--arg-help--")
                for _, slot_label, cid, char_name in selected:
                    put_text(f"{slot_label} · {char_name}").style("--arg-title--")
                    for card in by_char[cid]:
                        card_name = card["name"]
                        raw_val = rules.get(card_name) or norm_rules.get(rogue_cards.normalize(card_name), "")
                        norm_choice = rogue_cards.parse_form_choice(raw_val)
                        neutral_label = f"{ROGUE_CIRCLED_INDEX[5]} {t('Gui.Rogue.SparkFormNeutral')}"
                        options = (
                            [""]
                            + [str(f["index"]) for f in card["forms"]]
                            + [rogue_cards.NEUTRAL_FORM_VALUE]
                        )
                        options_label = (
                            [t("Gui.Rogue.SparkFormAuto")]
                            + [f"{ROGUE_CIRCLED_INDEX[f['index'] - 1]} {f['desc']}" for f in card["forms"]]
                            + [neutral_label]
                        )
                        help_text = None
                        if norm_choice == rogue_cards.NEUTRAL_FORM_VALUE:
                            current = rogue_cards.NEUTRAL_FORM_VALUE
                            help_text = neutral_label
                        elif norm_choice in options and norm_choice != "":
                            current = norm_choice
                            form = card["forms"][int(norm_choice) - 1]
                            help_text = f"{ROGUE_CIRCLED_INDEX[form['index'] - 1]} {form['desc']}"
                        elif raw_val:
                            current = ROGUE_SPARK_CUSTOM_OPTION
                            options.append(ROGUE_SPARK_CUSTOM_OPTION)
                            options_label.append(f"{t('Gui.Rogue.SparkFormCustom')}: {raw_val}")
                            help_text = raw_val
                        else:
                            current = ""

                        if rules.get(card_name) and help_text:
                            targets[card_name] = f"{card_name} · {help_text}"
                        pin_name = f"rogue_spark_card_{card['id']}"
                        put_arg_select({
                            "name": pin_name,
                            "title": card_name,
                            "value": current,
                            "options": options,
                            "options_label": options_label,
                            "help": help_text,
                        }).show()
                        pin_on_change(
                            name=pin_name,
                            onchange=partial(self._on_rogue_spark_card_change, card_name),
                            clear=True,
                        )

                        selected_gods = list(
                            god_rules.get(card_name)
                            or norm_god_rules.get(rogue_cards.normalize(card_name), [])
                        )
                        avail_gods = []
                        avail_god_labels = []
                        for entry in rogue_cards.god_spark_option_entries(card, current):
                            desc = entry['desc']
                            if desc in selected_gods:
                                continue
                            tags = [
                                tag for tag in (
                                    entry.get('god_name'),
                                    '出擊' if entry.get('is_sortie') else '',
                                ) if tag
                            ]
                            avail_gods.append(desc)
                            avail_god_labels.append(
                                f"{desc} ({' · '.join(tags)})" if tags else desc
                            )
                        god_help = (
                            t("Gui.Rogue.GodSparkOrderPrefix", items=" > ".join(
                                f"{idx}. {item}" for idx, item in enumerate(selected_gods, 1)
                            ))
                            if selected_gods
                            else t("Gui.Rogue.GodSparkHelpEmpty")
                        )
                        god_pin_name = f"rogue_god_spark_add_{card['id']}"
                        put_arg_select({
                            "name": god_pin_name,
                            "title": f"{card_name} · {t('Gui.Rogue.GodSparkTitle')}",
                            "value": "",
                            "options": [""] + avail_gods,
                            "options_label": [t("Gui.Rogue.GodSparkAdd")] + avail_god_labels,
                            "help": god_help,
                        }).show()
                        pin_on_change(
                            name=god_pin_name,
                            onchange=partial(self._on_rogue_god_spark_add, card_name),
                            clear=True,
                        )
                        if selected_gods:
                            buttons = []
                            for idx, desc in enumerate(selected_gods):
                                if idx > 0:
                                    buttons.append({"label": f"↑ {idx + 1}", "value": f"up:{idx}"})
                                buttons.append({"label": f"× {idx + 1}. {desc}", "value": f"del:{idx}"})
                            if len(selected_gods) >= 2:
                                buttons.append({"label": t("Gui.Rogue.GodSparkClear"), "value": "clear", "color": "danger"})
                            put_buttons(
                                buttons=buttons,
                                onclick=partial(self._on_rogue_god_spark_action, card_name),
                                small=True,
                            )

            with use_scope("rogue_spark_check_picker", clear=True):
                target = self._rogue_pin_or_config(config, "RogueSparkCheckCard")
                pin_name = "rogue_spark_check_card"
                put_arg_select({
                    "name": pin_name,
                    "title": t("ChaoszeroRogue.RogueSparkCheckCard.name"),
                    "help": t("ChaoszeroRogue.RogueSparkCheckCard.help"),
                    "value": target if target in targets else "",
                    "options": ["", *targets],
                    "options_label": [t("Gui.Rogue.Unselected"), *targets.values()],
                }).show()
                pin_on_change(name=pin_name, onchange=self._on_rogue_spark_check_card_change, clear=True)

    def _render_rogue_remove_picker(self, config=None) -> None:
        if not self._rogue_spark_active:
            return
        with self._get_rogue_picker_lock():
            by_char = rogue_cards.deck_catalog()
            delete_text = self._rogue_pin_or_config(config, "RogueDeleteFilter", "")
            rules = dict(rogue_cards.parse_delete_filter(delete_text))
            norm_rules = {rogue_cards.normalize(k): v for k, v in rules.items() if rogue_cards.normalize(k)}
            selected = [item for item in self._rogue_selected_slots(config) if item[2] in by_char]
            preferred_slot = self._rogue_remove_slot(config)
            ordered = [item for item in selected if item[0] == preferred_slot] + [
                item for item in selected if item[0] != preferred_slot
            ]
            kind_key = {"basic": "CardKindBasic", "spark": "CardKindSpark", "unique": "CardKindUnique"}

            with use_scope("rogue_remove_picker", clear=True):
                put_text(t("Gui.Rogue.RemovePickerTitle")).style("--arg-title--")
                if not ordered:
                    put_text(t("Gui.Rogue.RemovePickerEmpty")).style("--arg-help--")
                    return
                for slot_idx, slot_label, cid, char_name in ordered:
                    header = (
                        f"{slot_label} · {char_name}（{t('Gui.Rogue.PriorityTag')}）"
                        if slot_idx == preferred_slot
                        else f"{slot_label} · {char_name}"
                    )
                    put_text(header).style("--arg-title--")
                    for card in by_char[cid]:
                        card_name = card["name"]
                        max_count = card["count"]
                        raw_count = rules.get(card_name)
                        if raw_count is None:
                            raw_count = norm_rules.get(rogue_cards.normalize(card_name), 0)
                        current = str(min(max_count, max(0, int(raw_count))))
                        options = ["0"] + [str(n) for n in range(1, max_count + 1)]
                        options_label = [t("Gui.Rogue.RemoveKeep")] + [
                            t("Gui.Rogue.RemoveOne") if n == 1 else t("Gui.Rogue.RemoveCount", count=n)
                            for n in range(1, max_count + 1)
                        ]
                        pin_name = f"rogue_remove_card_{card['id']}"
                        put_arg_select({
                            "name": pin_name,
                            "title": card_name,
                            "value": current,
                            "options": options,
                            "options_label": options_label,
                            "help": t(f"Gui.Rogue.{kind_key[card['kind']]}", count=max_count),
                        }).show()
                        pin_on_change(
                            name=pin_name,
                            onchange=partial(self._on_rogue_remove_card_change, card_name),
                            clear=True,
                        )

    def _update_rogue_hidden_filter(self, arg_name: str, updater, *args) -> None:
        current = self._rogue_pin_or_config(None, arg_name, "")
        updated = updater(current, *args)
        self._rogue_hidden_values[arg_name] = updated
        self.modified_config_queue.put({
            "name": f"ChaoszeroRogue.ChaoszeroRogue.{arg_name}",
            "value": updated,
        })

    def _on_rogue_spark_card_change(self, card_name: str, new_value: str) -> None:
        if new_value == ROGUE_SPARK_CUSTOM_OPTION:
            return
        with self._get_rogue_picker_lock():
            self._update_rogue_hidden_filter("RogueSparkFilter", rogue_cards.update_spark_filter, card_name, new_value)
            self._render_rogue_spark_picker()

    def _on_rogue_god_spark_add(self, card_name: str, new_affix: str) -> None:
        affix = (new_affix or "").strip()
        if not affix:
            return
        with self._get_rogue_picker_lock():
            god_rules = rogue_cards.parse_god_spark_filter(self._rogue_pin_or_config(None, "RogueGodSparkFilter", ""))
            norm_rules = {rogue_cards.normalize(k): v for k, v in god_rules.items()}
            items = list(god_rules.get(card_name) or norm_rules.get(rogue_cards.normalize(card_name), []))
            if affix not in items:
                items.append(affix)
            self._update_rogue_hidden_filter("RogueGodSparkFilter", rogue_cards.update_god_spark_filter, card_name, items)
            self._render_rogue_spark_picker()

    def _on_rogue_god_spark_action(self, card_name: str, action: str) -> None:
        with self._get_rogue_picker_lock():
            god_rules = rogue_cards.parse_god_spark_filter(self._rogue_pin_or_config(None, "RogueGodSparkFilter", ""))
            norm_rules = {rogue_cards.normalize(k): v for k, v in god_rules.items()}
            items = list(god_rules.get(card_name) or norm_rules.get(rogue_cards.normalize(card_name), []))
            if action == "clear":
                items = []
            elif isinstance(action, str) and ":" in action:
                op, raw_idx = action.split(":", 1)
                try:
                    idx = int(raw_idx)
                except ValueError:
                    return
                if op == "up" and 1 <= idx < len(items):
                    items[idx - 1], items[idx] = items[idx], items[idx - 1]
                elif op == "del" and 0 <= idx < len(items):
                    items.pop(idx)
            self._update_rogue_hidden_filter("RogueGodSparkFilter", rogue_cards.update_god_spark_filter, card_name, items)
            self._render_rogue_spark_picker()

    def _on_rogue_spark_check_card_change(self, value: str) -> None:
        with self._get_rogue_picker_lock():
            self._update_rogue_hidden_filter("RogueSparkCheckCard", lambda _: value or "")

    def _on_rogue_remove_card_change(self, card_name: str, new_value: str) -> None:
        with self._get_rogue_picker_lock():
            self._update_rogue_hidden_filter("RogueDeleteFilter", rogue_cards.update_delete_filter, card_name, new_value)

    def _render_rogue_event_recorder(self) -> None:
        summary = rogue_events.summarize_seen_events()
        total_seen = sum(item["seen"] for item in summary)
        total_all = sum(item["total"] for item in summary)
        with use_scope("rogue_event_recorder", clear=True):
            put_html('<hr class="hr-group">')
            put_text(t("Gui.Rogue.EventRecorderTitle")).style("--arg-title--")
            put_text(t("Gui.Rogue.EventRecorderHelp", seen=total_seen, total=total_all)).style("--arg-help--")
            put_buttons(
                buttons=[
                    {"label": t("Gui.Rogue.EventRecorderRefresh"), "value": "refresh"},
                    {"label": t("Gui.Rogue.EventRecorderClear"), "value": "clear", "color": "danger"},
                ],
                onclick=[self._render_rogue_event_recorder, self._clear_rogue_event_recorder],
                small=True,
            )
            for item in summary:
                lines = [
                    f"{'✓' if is_seen else '○'} {ev_name} ({ev_id})"
                    for ev_id, ev_name, is_seen in item["events"]
                ]
                put_collapse(
                    title=f"{item['world']}　{item['seen']} / {item['total']}",
                    content=[put_text("\n".join(lines)).style("white-space: pre-wrap; font-size: 0.85rem;")],
                )

    def _clear_rogue_event_recorder(self) -> None:
        rogue_events.clear_seen_events()
        self._render_rogue_event_recorder()
        toast(t("Gui.Rogue.EventRecorderCleared"), color="success")


ROGUE_PICKS_MAX_BYTES = 2 * 1024 * 1024


def rogue_selector_picks_endpoint(key=None):
    """Return a Starlette GET/POST handler syncing the WebUI selector with `config/rogue/rogue_event_picks.json`."""

    async def handle(request):
        if key is not None:
            supplied = request.headers.get("X-Alas-Key") or ""
            if not hmac.compare_digest(supplied, str(key)):
                return JSONResponse({"ok": False, "error": "Unauthorized"}, status_code=401)
        if request.method == "GET":
            try:
                source, payload = rogue_events.load_event_picks_payload()
            except (OSError, ValueError) as error:
                logger.warning("Failed to load rogue event picks for selector: %s", error)
                return JSONResponse({"ok": False, "error": str(error)}, status_code=500)
            return JSONResponse(
                {"ok": True, "source": source, "version": payload["version"], "picks": payload["picks"]},
                headers={"Cache-Control": "no-store"},
            )
        body = await request.body()
        if len(body) > ROGUE_PICKS_MAX_BYTES:
            return JSONResponse({"ok": False, "error": "Payload too large"}, status_code=413)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            return JSONResponse({"ok": False, "error": f"Invalid JSON: {error}"}, status_code=400)
        try:
            count = rogue_events.save_event_picks_payload(payload)
        except ValueError as error:
            return JSONResponse({"ok": False, "error": str(error)}, status_code=400)
        except (OSError, Timeout) as error:
            logger.warning("Failed to save rogue event picks from selector: %s", error)
            return JSONResponse({"ok": False, "error": str(error)}, status_code=500)
        logger.info("Saved %s rogue event pick(s) to %s via WebUI selector", count, rogue_events.EVENT_PICKS_FILE)
        return JSONResponse({"ok": True, "count": count, "path": "config/rogue/rogue_event_picks.json"})

    return handle
