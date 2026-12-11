import base64
from io import BytesIO

from PIL import Image
from fastapi.testclient import TestClient

from app.api import app
from app.image_report import photo_report
from app.models import Evidence, SourceType


def picture(size=(100, 80)):
    stream = BytesIO()
    Image.new("RGB", size, "white").save(stream, format="PNG")
    return stream.getvalue()


def damage(source="photo.png#box", box=None, size=None):
    return Evidence(evidence_id="ev-image-test", source_type=SourceType.IMAGE,
        source_ref=source, claim="Detected dent", confidence=.8,
        attributes={"damage_type": "dent", "box_xyxy_pixels": box or [10, 20, 50, 60],
                    "image_size_pixels": size or [100, 80]})


def test_preview_matches_photo_and_evidence_coordinates(tmp_path):
    (tmp_path / "photo.png").write_bytes(picture())
    photos = photo_report([{"type": "image", "path": "photo.png", "original_name": "My photo.png"}], tmp_path, [damage()])
    photo = photos[0]
    assert photo["name"] == "My photo.png"
    assert photo["detections"][0]["box_xyxy_pixels"] == [10, 20, 50, 60]
    preview = base64.b64decode(photo["preview_url"].split(",", 1)[1])
    with Image.open(BytesIO(preview)) as image:
        assert image.size == (100, 80)
        assert image.format == "JPEG"


def test_no_detection_and_invalid_boxes_are_not_invented(tmp_path):
    (tmp_path / "photo.png").write_bytes(picture())
    attachments = [{"type": "image", "path": "photo.png", "original_name": "photo"}]
    for rows in [[], [damage(box=[0, 0, 101, 80])], [damage(size=[80, 100])], [damage(source="another.png#box")], [damage(box=[0, 0, float("nan"), 20])]]:
        photo = photo_report(attachments, tmp_path, rows)[0]
        assert photo["detections"] == []
        assert photo["message"]


def test_uploaded_photos_remain_in_report_after_cleanup_and_do_not_collide(monkeypatch, stub_local_nli):
    from app.readers import image_reader
    monkeypatch.setattr(image_reader, "detect", lambda path: [{"damage_type": "dent", "confidence_of_image": .8,
        "box_xyxy_pixels": [10, 20, 50, 60], "image_size_pixels": [100, 80]}])
    response = TestClient(app).post("/api/claims", data={
        "incident_date": "2026-11-17", "description": "Parking collision", "estimated_amount_eur": "100"},
        files=[("images", ("same.png", picture(), "image/png")), ("images", ("same.png", picture(), "image/png"))])
    assert response.status_code == 201, response.text
    photos = response.json()["photos"]
    assert len(photos) == 2
    assert photos[0]["source_ref"] != photos[1]["source_ref"]
    for photo in photos:
        assert photo["preview_url"].startswith("data:image/jpeg;base64,")
        assert len(photo["detections"]) == 1
        assert photo["detections"][0]["box_xyxy_pixels"] == [10, 20, 50, 60]


def test_diagram_has_no_fake_box_or_inline_svg(tmp_path):
    photo = photo_report([{"type": "image", "path": "diagram.svg", "original_name": "diagram"}], tmp_path, [])[0]
    assert "preview_url" not in photo
    assert photo["detections"] == []


def test_vision_cutoff_keeps_only_reliable_boxes_or_single_class_label():
    from app.readers.image_reader import IMAGE_AGENT_DIR
    import sys
    sys.path.insert(0, str(IMAGE_AGENT_DIR))
    from image_agent.detector import select_detections

    def prediction(label, confidence):
        return {"damage_type_CV": label, "confidence_of_image": confidence, "box_xyxy_pixels": [10, 20, 50, 60]}

    dent = prediction("dent", 0.59)
    tear = prediction("tear", 0.60)
    assert select_detections([dent, tear]) == [{**tear, "report_box": True}]
    assert select_detections([dent, prediction("tear", 0.59)]) == []
    assert select_detections([dent, prediction("dent", 0.4)]) == [{
        "damage_type_CV": "dent", "confidence_of_image": 0.59, "report_box": False}]


def test_exif_photo_is_upright_and_large_preview_keeps_original_coordinate_space(tmp_path):
    path = tmp_path / "photo.jpg"
    image = Image.new("RGB", (2000, 1000), "white")
    exif = Image.Exif()
    exif[274] = 6
    image.save(path, exif=exif)
    photo = photo_report([{"type": "image", "path": path.name, "original_name": path.name}], tmp_path,
        [damage(source=path.name + "#box", size=[1000, 2000])])[0]
    assert (photo["width"], photo["height"]) == (1000, 2000)
    assert len(photo["detections"]) == 1
    with Image.open(BytesIO(base64.b64decode(photo["preview_url"].split(",", 1)[1]))) as preview:
        assert preview.size == (800, 1600)
        assert not preview.getexif()
