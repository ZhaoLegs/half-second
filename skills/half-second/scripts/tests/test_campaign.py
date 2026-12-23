"""商拍分镜预检只使用临时文件，独立核对原词、附件与重复取景。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "brief_check.py"


def shot(i, **changes):
    plan = {"lead": "反应", "view": "平视", "layout": "人右机左",
            "moment": "她看着屏幕停住了招手的动作", "focus": "对焦近眼，远处球场略虚",
            "light": "侧光从颧面收到耳前，银边接光"}
    return {"id": str(i), "campaign": dict(plan, **changes), "capture": "fresh",
            "prompt": "23岁东亚女生。" + "。".join(plan[k] for k in ("moment", "focus", "light")),
            "skin_reference": {"mode": "local", "source": "日光参考", "detail": "颧面亮，耳前收暗",
                               "reason": "仅可本地观察"}}


class CampaignCheck(unittest.TestCase):
    def run_check(self, shots, meta=None, log=None, flags=(), exit_code=0):
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            def save(name, data):
                (batch / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
            save("镜头.json", shots)
            if meta is not None:
                save("批次.json", meta)
            if log is not None:
                save("生成记录.json", {"shots": log})
            before = {p.name: p.read_bytes() for p in batch.iterdir()}
            proc = subprocess.run([sys.executable, "-B", str(SCRIPT), tmp, *flags],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, exit_code, proc.stderr or proc.stdout)
            self.assertEqual(before, {p.name: p.read_bytes() for p in batch.iterdir()})
            return proc.stdout.splitlines()[1:]

    def test_batch_duplicates_vary_each_axis_and_honor_fixed_campaign(self):
        rows = [shot(i) for i in range(3)]
        meta = {"require_campaign_review": True}
        self.assertEqual(len(self.run_check(rows, meta)), 3)
        self.assertFalse(self.run_check(rows))
        self.assertFalse(self.run_check(rows, dict(meta, campaign_lock="用户要求同构图对比机身")))
        rows[2]["campaign"]["lead"] = "动作"
        self.assertEqual(len(self.run_check(rows, meta)), 2)
        rows[1]["campaign"].update(layout="人左机右", view="俯拍")
        self.assertFalse(self.run_check(rows, meta))
        self.assertFalse(self.run_check([rows[0], rows[0], {"capture": "edit", "prompt": "只改手机"}], meta))

    def test_repeated_grip_despite_different_plans_and_optional_check(self):
        rows = [shot("A", lead="机身", layout="上下", view="仰拍"),
                shot("B", lead="动作", layout="前后", view="俯拍"), shot("C")]
        for row, grip in zip(rows, ("左手竖握唯一一部银色裸机", "右手单独稳握一部掌心大小的裸机，手机竖直",
                                    "左手屈肘自然竖握手机，不要双手横拍")):
            row.update(visible_face="back", render=f"横幅。{grip}。" + row["prompt"])
        rows[0]["prompt"] += "。两手横拍手机。"
        rows[1]["action_plan"] = {"owner": "双手横握手机", "visible": rows[1].pop("visible_face")}
        out = self.run_check(rows, flags=("--campaign",))
        self.assertEqual(len(out), 1)
        self.assertIn("A、B、C", out[0])
        self.assertIn("单手竖持", out[0])
        self.assertIn("机背", out[0])
        self.assertEqual(out, self.run_check(rows, flags=("--campaign", "--check"), exit_code=1))
        meta = {"require_campaign_review": True, "campaign_lock": "用户指定统一竖握对照"}
        self.assertFalse(self.run_check(rows, meta, flags=("--check",)))

    def test_grip_requires_positive_consistent_evidence_across_new_shots(self):
        meta = {"require_campaign_review": True}
        rows = [shot(1, lead="机身", layout="上下", view="仰拍"), shot(2), shot(3)]
        for row in rows:
            row.update(visible_face="back", render=" ", prompt=row["prompt"] + "。单手竖持手机。")
        self.assertEqual(len(self.run_check(rows, meta, flags=("--check",), exit_code=1)), 1)
        self.assertFalse(self.run_check(rows[:1], meta))
        self.assertFalse(self.run_check(rows[:2], meta))
        edit = dict(rows[2], id="4", render="请只改背景。" + rows[2]["prompt"])
        self.assertIn("1、2、3 均为", self.run_check([*rows, edit], meta)[0])
        for change in ({"capture": "edit"}, {"visible_face": "edge"}, {"visible_face": "front"},
                       {"visible_face": "unknown"}, {"render": "请只改背景。" + rows[2]["prompt"]}):
            self.assertFalse(self.run_check([*rows[:2], dict(rows[2], **change)], meta), change)
        for grip in ("避免单手竖握手机，手机立在桌架上", "不再单手竖握手机", "竖幅，单手握住手机",
                     "单手握手机，摄影师竖拍人物", "单手竖握手机或横握手机", "左手托住手机，右手竖握手机",
                     "双手竖握手机", "两手横拍", "单手横握手机", "右手竖握球拍，手机靠在书挡上"):
            rows[2]["render"] = shot(3)["prompt"] + "。" + grip
            self.assertFalse(self.run_check(rows, meta, flags=("--check",)), grip)

    def test_repeated_two_hand_landscape_is_also_detected(self):
        rows = [shot(1, lead="机身", layout="上下", view="仰拍"), shot(2), shot(3)]
        for row, grip in zip(rows, ("两手横拍", "双手持机，手机横向", "双手把手机横着举起")):
            row.update(visible_face="front", prompt=row["prompt"] + "。" + grip)
        out = self.run_check(rows, flags=("--campaign",))
        self.assertEqual(len(out), 1)
        self.assertIn("双手横持、露出屏幕", out[0])

    def test_render_overrides_draft_and_plan_cannot_replace_actual_input(self):
        row = shot(1)
        row.update(render=row["prompt"].replace("对焦近眼", "全景"), render_references=[],
                   planned_references=["预选.png"])
        record = {"id":"1", "actual_prompt":row["render"], "render_references":[], "attachment_count":0}
        out = self.run_check([row], log=[record], flags=("--campaign",))
        self.assertEqual(len(out), 2)
        self.assertTrue(any("focus" in note for note in out))
        self.assertTrue(any("reference_change" in note for note in out))
        row["campaign"]["focus"] = "全景，远处球场略虚"
        row["reference_change"] = "新拍工具没有独立的风格输入"
        self.assertFalse(self.run_check([row], log=[record], flags=("--campaign",)))
        row["campaign"]["light"] = "暖色反光"
        self.assertEqual(len(self.run_check([row], log=[record], flags=("--campaign", "--check"), exit_code=1)), 1)

    def test_missing_proof_on_nonportrait_and_missing_plan(self):
        row = shot(1)
        row["render"] = "手部特写。" + row["prompt"]
        row["render_references"] = []
        self.assertTrue(any("生成记录" in n for n in self.run_check([row], flags=("--campaign",))))
        row.pop("campaign")
        self.assertTrue(any("campaign" in n for n in self.run_check([row], flags=("--campaign",))))

    def test_missing_reference_even_if_records_agree(self):
        row = shot(1)
        paths = ["missing.jpg"]
        roles = {paths[0]: "侧光与肤色"}
        row.update(render=row["prompt"], render_references=paths, reference_roles=roles,
                   skin_reference={"mode":"attached","source":paths[0],"detail":"眼下短影"})
        logged = {"id":"1","actual_prompt":row["prompt"],"render_references":paths,
                  "attachment_count":1,"reference_roles":roles}
        out = self.run_check([row], log=[logged], flags=("--campaign",))
        self.assertEqual(len(out), 1)
        self.assertIn("missing.jpg", out[0])
