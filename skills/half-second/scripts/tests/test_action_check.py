import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "action_check.py"
PLAN = {
    "trigger": "琴声刚停",
    "owner": "她左手竖握手机，右手食指停在琴键上",
    "support": "左肘收在身侧，机身下角贴掌根",
    "gaze": "刚才弹错的白键",
    "moment": "刚开口问这一节要慢多少",
    "visible": "front",
}


class ActionCheckTest(unittest.TestCase):
    def report(self, *shots, invalid=False, look=False):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "镜头.json"
            data = json.dumps(shots, ensure_ascii=False)
            source.write_text(data, encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), folder, *(["--look"] if look else [])],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2 if invalid else 0, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(source.read_text(encoding="utf-8"), data)
            self.assertEqual(list(Path(folder).iterdir()), [source])
            return result.stderr if invalid else result.stdout

    def test_optional_plan_and_legacy_face_values(self):
        report = self.report(
            {"prompt": "站在窗边看书"},
            {"visible_face": "edge", "render": "只见一线侧框"},
            {"visible_face": "none", "prompt": "空景"},
            {"visible_face": "mixed", "render": "两部手机，机背可见，屏幕可见"},
            {"visible_face": "unknown", "prompt": "只见机背"},
            {"visible_face": "front", "action_plan": PLAN, "render": "她左手持机，斜见屏幕"})
        self.assertIn("仅供人工复核", report)
        self.assertEqual(len(report.splitlines()), 1)

    def test_plan_fields_and_malformed_input(self):
        report = self.report(
            {"id": "A1", "action_plan": {"support": " ", "gaze": False}},
            {"id": "A2", "action_plan": "从肩后拍"},
            {"id": "A3", "action_plan": dict(PLAN, visible="左边")},
            {"id": "A4", "render_references": [None]})
        for key in PLAN:
            self.assertIn("A1 请补写 action_plan." + key, report)
        self.assertIn("A2 action_plan 应为分镜对象", report)
        self.assertIn("A3 action_plan.visible 只填 front 或 back", report)
        self.assertIn("A4 render_references", report)
        self.assertIn("镜头对象列表", self.report("左手持机", invalid=True))

    def test_render_precedence_and_hand_conflicts(self):
        report = self.report(
            {"id": "A1", "action_plan": PLAN, "render": "左手持机", "prompt": "右手持机"},
            {"id": "A2", "action_plan": PLAN, "render": " ", "prompt": "右手竖握一部银色 iPhone"},
            {"id": "A3", "action_plan": dict(PLAN, support="左手在身后撑地")},
            {"id": "A4", "render": "她右手拿着手机又拉行李箱"},
            {"id": "A5", "render": "双手揉面，左手持机"},
            {"id": "A6", "action_plan": dict(PLAN, moment="先读消息，然后抬头回答")})
        self.assertNotIn("A1", report)
        self.assertIn("A2 分镜用左手持机，摄影词用右手", report)
        self.assertIn("A3 分镜中左手既持机又撑地", report)
        self.assertIn("A4 摄影词中右手既持机又拉行李箱", report)
        self.assertIn("A5 摄影词中左手既持机又揉面", report)
        self.assertIn("A6 moment 写了连续动作", report)

    def test_distinct_actors_cooperation_and_negative_constraints(self):
        report = self.report(
            {"render": "双手托住手机，左手托底，右手拇指按快门"},
            {"render": "右手持机，右手轻托手机下角，左手拉着箱子"},
            {"render": "她右手持机，同伴右手在身后撑地"},
            {"render": "女生左手持机，男生左手撑地"},
            {"render": "双手揉面，手机放在台面上，屏幕朝上"},
            {"render": "她右手持机，避免右手撑地。不要露出机背，只见手机正面", "visible_face": "front"},
            {"render": "她右手持机，屏幕朝本人，摄影机看见机背", "visible_face": "back"},
            {"render": "她左手托手机，手指绕过机背，斜见屏幕", "visible_face": "front"})
        self.assertEqual(len(report.splitlines()), 1)

    def test_only_fresh_capture_uses_base_as_current_negative(self):
        shot = {"base": "底片/01.png", "action_plan": PLAN, "render": "右手持机，只见机背"}
        report = self.report(dict(shot, id="fresh", capture="fresh"), dict(shot, id="legacy"),
                             dict(shot, id="edit", capture="edit"))
        self.assertIn("fresh 分镜用左手持机，摄影词用右手", report)
        self.assertIn("fresh 摄影词拍到机背", report)
        self.assertNotIn("legacy", report)
        self.assertNotIn("edit", report)

    def test_trace_visible_arm_before_identifying_the_thumb(self):
        def look(text, **plan):
            return self.report({"action_plan": dict(PLAN, **plan), "render": text}, look=True)
        self.assertIn("实际持机侧", look("从左肩后拍，左肘搭左膝"))
        self.assertIn("同侧耳", look("手机贴在自己的右耳", visible="back"))
        self.assertNotIn("同侧耳", look("避免贴耳，眼睛看白键"))
        for text in ("镜像竖拍", "双手横屏取景", "自拍"):
            self.assertNotIn("实际持机侧", look(text))
        self.assertNotIn("实际持机侧", look("只见机背", visible="back"))

    def test_single_shooter_viewfinder_vs_photographer(self):
        plan = dict(PLAN, gaze="相机取景框里的风向袋", moment="拇指触到快门")
        notes = self.report({"action_plan": plan, "render": "她正竖拍风向袋，回望摄影师"})
        self.assertIn("分镜要求看取景器", notes)
        for text in ("她望向取景框，不看向摄影师", "她望向取景框，避免直视镜头",
                     "她在自拍，直视镜头", "同伴看向摄影师，她看着取景框",
                     "先看向摄影师再看取景框", "她看镜头里的风向袋", "从肩后看向海面，抬手竖拍"):
            with self.subTest(text=text):
                self.assertEqual(len(self.report({"action_plan": plan, "render": text}).splitlines()), 1)

    def test_read_only_viewing_notes_follow_the_actual_plan(self):
        notes = self.report(
            {"id": "A1", "action_plan": PLAN},
            {"id": "A2", "action_plan": dict(PLAN, gaze="取景框", moment="拇指触键")},
            {"id": "A3", "action_plan": dict(PLAN, gaze="两人看同一部手机", visible="back")},
            {"id": "A4", "action_plan": dict(PLAN, owner="手机放支架", moment="双手揉面")},
            {"id": "A5", "render": "没有分镜的旧片"}, look=True)
        self.assertEqual(notes.count("原图待看"), 4)
        for cue in ("唇线", "取景框", "回头亮屏", "下巴留缝", "应见机背", "接触影"):
            self.assertIn(cue, notes)
        self.assertNotIn("通过", notes)
        self.assertNotIn("A5", notes)

    def test_viewing_notes_trace_arms_and_both_frame_edges(self):
        shot = {"action_plan": dict(PLAN, owner="左手持机，右臂搭椅背"),
                "render": "中景，从左肩后向下俯拍，横构图，左手竖握手机。"}
        self.assertEqual(len(self.report(shot).splitlines()), 1)
        notes = self.report(shot, look=True)
        self.assertIn("第三条前臂", notes)
        self.assertIn("发顶上方与弯肘下方", notes)
        self.assertNotIn("前摄开孔", notes)
        self.assertNotIn("需修", notes)
        notes = self.report({"action_plan": PLAN, "render": "近景，右手在身后抓着座椅。"}, look=True)
        self.assertIn("第三条前臂", notes)
        self.assertNotIn("发顶上方", notes)

    def test_voice_edge_and_landscape_camera(self):
        shot = {"action_plan": dict(PLAN, visible="back"), "reference_faces": {"back.jpg":"back"}, "render_references": ["back.jpg"],
                "render": "屏幕朝上，底边朝嘴唇，只露薄边"}
        self.assertIn("移除机背附件", self.report(shot))
        self.assertNotIn("移除机背附件", self.report(dict(shot, render_references=[])))
        note = self.report(dict(shot, render="两手分托横放手机，三摄全露"), look=True)
        self.assertIn("三颗镜头", note)
        self.assertNotIn("前摄开孔", note)
        self.assertNotIn("三颗镜头", self.report(dict(shot, render="横构图，竖握手机，三摄全露"), look=True))

    def test_edge_voice_without_front_or_back_plan(self):
        shot = {"visible_face":"edge", "render":"发语音，玻璃向上", "inspect":"核对扶手支点"}
        note = self.report(shot, look=True)
        self.assertIn("凸起应在下方", note)
        self.assertIn("核对扶手支点", note)
        self.assertNotIn("侧拍口述", self.report(dict(shot, render="避免发语音"), look=True))
        self.assertIn("移除机背附件", self.report(dict(shot, reference_faces={"back.jpg":"back"}, render_references=["back.jpg"])))

    def test_landscape_lens_description(self):
        shot = {"action_plan":dict(PLAN, visible="back"), "render":"横持手机，三颗黑色大圆镜头构成三角"}
        self.assertIn("三颗镜头分别核对", self.report(shot, look=True))
        self.assertNotIn("三颗镜头分别核对", self.report(dict(shot, render="横持手机，两颗镜头"), look=True))

    def test_horizontal_grip_review_separates_perspective_and_reach(self):
        plan = dict(PLAN, owner="双手横握，每只手分持一端", support="手臂向斜前方伸出，双肘微弯",
                    visible="back", moment="风吹起衣摆，等候飞鸟入画")
        shot = {"action_plan": plan, "render": "28mm 低机位中景，手机横置，三枚镜头紧凑成三角形。"}
        self.assertEqual(len(self.report(shot).splitlines()), 1)
        notes = self.report(shot, look=True)
        for cue in ("左右肩", "肘、腕", "上臂与前臂的投影", "广角伸臂", "三颗镜头分别核对"):
            self.assertIn(cue, notes)
        for variant in (dict(shot, render="50mm，避免广角"),
                        dict(shot, action_plan=dict(plan, support="双肘搁在栏杆上，避免手臂伸直"))):
            notes = self.report(variant, look=True)
            self.assertIn("上臂与前臂的投影", notes)
            self.assertNotIn("广角伸臂", notes)
        for grip in ("单手横持手机", "双手竖握手机，横构图", "手机横置在支架上，双手托着杯子"):
            notes = self.report({"action_plan": dict(plan, owner=grip), "render": "广角低机位"}, look=True)
            self.assertNotIn("上臂与前臂的投影", notes)
            self.assertNotIn("广角伸臂", notes)

    def test_hands_free_piano_prompts_support_and_elbow_instead_of_lips(self):
        plan = dict(PLAN, owner="手机独立放在谱架上，右手停在琴键上，左手搁在腿上",
                    support="底部有托边，背面靠板", gaze="谱架上的手机屏幕", moment="侧脸转向手机开口提问")
        shot = {"action_plan": plan, "render": "侧拍中近景，嘴唇微张，轻声问下一段怎么弹。"}
        for variant in (shot, dict(shot, visible_face="edge"),
                        {"render": "肩后拍到腰下，手机竖靠谱架，双手停在琴键上。"},
                        {"visible_face": "edge", "render": "近景，手机靠在琴架上，她开口发语音。"}):
            notes = self.report(variant, look=True)
            for cue in ("支点", "接触影", "下沿", "肘尖"):
                self.assertIn(cue, notes)
            for cue in ("唇线", "唇前距离", "托机手", "手指遮挡"):
                self.assertNotIn(cue, notes)
        self.assertNotIn("肘尖", self.report(dict(shot, render="琴房全景"), look=True))
        notes = self.report({"action_plan": PLAN, "render": "近景，左手竖握手机，谱架上放着乐谱。"}, look=True)
        self.assertIn("唇线", notes)
        self.assertNotIn("接触影", notes)
        self.assertNotIn("肘尖", notes)

    def test_prompt_only_shots_keep_pose_cues(self):
        notes = self.report({"prompt": "28mm 低机位，男生双手横握手机，手臂向前送出。"}, look=True)
        self.assertIn("广角伸臂", notes)
        self.assertIn("上臂与前臂的投影", notes)
        notes = self.report({"prompt": "近景。手机竖靠在谱架上，女生开口提问。"}, look=True)
        self.assertIn("肘尖", notes)
        self.assertIn("接触影", notes)
        self.assertNotIn("唇线", notes)

    def test_window_and_secondary_objects_are_visual_checks_only(self):
        shot = {"prompt": "池边有椅背", "render": "舷窗旁发语音，冰棒略虚。"}
        self.assertEqual(len(self.report(shot).splitlines()), 1)
        notes = self.report(shot, look=True)
        for cue in ("近眼", "耳侧暗面", "指节", "遮住冰棒", "机底朝嘴角"):
            self.assertIn(cue, notes)
        self.assertNotIn("椅背线", notes)
        notes = self.report({"prompt": "泳池旁，女孩拿着水杯。避免拍到窗框。"}, look=True)
        self.assertIn("椅背线", notes)
        self.assertIn("遮住水杯", notes)
        self.assertNotIn("耳侧暗面", notes)

    def test_low_voice_cue_follows_the_phone_and_not_another_object(self):
        shot = {"visible_face": "edge", "render": "发语音，底端向嘴角略倾，相隔一掌。"}
        notes = self.report(shot, look=True)
        for cue in ("可能偏低", "机底朝嘴角", "侧拍口述"):
            self.assertIn(cue, notes)
        for text in ("发语音，机底靠近嘴角，冰棒停在胸前。", "她发语音，避免手机停在胸前。",
                     "手机停在胸前，她看着屏幕，嘴唇微张。", "免提发语音，手机停在胸前。"):
            with self.subTest(text=text):
                self.assertNotIn("可能偏低", self.report({"render": text}))
        notes = self.report({"render": "窗边发语音，手机放在支架上，机底停在胸前。"}, look=True)
        self.assertIn("耳侧暗面", notes)
        self.assertNotIn("可能偏低", notes)
        self.assertNotIn("机底朝嘴角", notes)

    def test_landscape_grip_needs_support_in_actual_prompt(self):
        shot = {"capture": "fresh", "base": "底片.png", "visible_face": "back",
                "render": "双手横握一部银色手机跟拍，机背可见。"}
        notes = self.report(shot, look=True)
        for cue in ("哪端承重", "闪光灯", "指缘", "上臂与前臂的投影"):
            self.assertIn(cue, notes)
        self.assertNotIn("哪端承重", self.report(dict(shot, capture="edit")))
        self.assertNotIn("哪端承重", self.report(dict(shot, capture="edit", base="")))
        supported = self.report(dict(shot, render=shot["render"] + "左手托住机身下角。"), look=True)
        self.assertNotIn("哪端承重", supported)
        self.assertIn("闪光灯", supported)
        for text in ("单手横持手机跟拍", "双手竖握手机取景，横构图", "避免双手横握手机追拍", "双手横握手机看视频",
                     "手机横置在支架上取景，双手托着水杯"):
            with self.subTest(text=text):
                notes = self.report({"render": text}, look=True)
                self.assertNotIn("哪端承重", notes)
                self.assertNotIn("闪光灯", notes)

    def test_horizontal_phone_not_horizontal_picture(self):
        plan = dict(PLAN, owner="两手分持横机左右短边", gaze="取景框", moment="右拇指搭快门")
        notes = self.report({"action_plan": plan, "prompt": "中景，右肩后方平视。"}, look=True)
        for cue in ("前摄开孔", "发顶上方", "回头亮屏"):
            self.assertIn(cue, notes)
        notes = self.report(
            {"action_plan": dict(plan, visible="back")},
            {"action_plan": PLAN, "prompt": "中景，俯拍，横握手机。", "render": "横构图，中景，平视，避免右手搭椅背。"},
            {"action_plan": PLAN, "render": "中景，身后是座椅。竖握手机看横屏视频。不要俯拍，不要横握手机。"}, look=True)
        for cue in ("前摄开孔", "发顶上方", "第三条前臂"):
            self.assertNotIn(cue, notes)

    def test_reference_faces_are_explicit_and_path_specific(self):
        shot = {"visible_face": "front", "render_references": ["one/back.jpg"]}
        self.assertNotIn("附件 back.jpg", self.report(shot))
        self.assertNotIn("附件 back.jpg", self.report(dict(shot, reference_faces={"two/back.jpg": "back"})))
        self.assertIn("附件 back.jpg", self.report(dict(shot, reference_faces={"one/back.jpg": "back"})))
        self.assertIn("reference_faces", self.report(dict(shot, reference_faces=[])))

    def test_camera_faces_and_only_actual_references(self):
        report = self.report(
            {"id": "A1", "action_plan": PLAN, "visible_face": "back"},
            {"id": "A2", "action_plan": PLAN, "render": "只见机背"},
            {"id": "A3", "visible_face": "back", "prompt": "屏幕朝镜头"},
            {"id": "A4", "render": "只见机背，正面玻璃可见"},
            {"id": "A5", "action_plan": PLAN, "reference_faces":{"device/back.jpg":"back"}, "render_references": ["device/back.jpg"]},
            {"id": "A6", "prompt": "机背入镜", "reference_faces":{"原图/display.webp":"front"}, "render_references": ["原图/display.webp"]},
            {"id": "A7", "visible_face": "front", "reference_faces": {"sample.png":"back", "front.png":"front"},
             "render_references": ["其他参考.jpg", "front.png"]},
            {"id": "A8", "base": "原图.png", "visible_face": "front", "render": "保留原图可见机背",
             "reference_faces": {"sample.png":"back"}, "render_references": ["原图.png", "sample.png"]})
        self.assertIn("A1 分镜 visible=front 与 visible_face=back", report)
        self.assertIn("A2 摄影词拍到机背", report)
        self.assertIn("A3 摄影词拍到正面", report)
        self.assertIn("A4 摄影词同时要求正面和机背", report)
        self.assertIn("A5 附件 back.jpg 展示机背", report)
        self.assertIn("A6 附件 display.webp 展示正面", report)
        self.assertNotIn("A7", report)
        self.assertNotIn("A8", report)


if __name__ == "__main__":
    unittest.main()
