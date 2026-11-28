import cv2
import pytest

from autopack.demo_images import draw_box


@pytest.mark.parametrize(("label", "box", "decision", "reason"), [
    (None, False, "review", "box_not_confirmed"),
    (None, True, "reject", "missing_label"),
    (((160, 120), (64, 31), 0), True, "accept", "within_tolerance"),
    (((205, 120), (64, 31), 0), True, "reject", "misplaced_label"),
    (((160, 120), (64, 31), 22), True, "reject", "misplaced_label"),
    (((160, 120), (25, 12), 0), True, "review", "ambiguous_label"),
])
def test_controlled_image_geometry(label, box, decision, reason):
    from autopack.quality import inspect_label

    result = inspect_label(draw_box(label, box=box))
    assert (result.decision, result.reason) == (decision, reason)


def test_inspection_blocks_wrapping(tmp_path):
    from autopack.controlador import Controlador
    from autopack.objetos import crear_dispositivos
    from autopack.quality import inspect_label
    from autopack.registro import Registro
    from autopack.vision import VisionSimulada

    trace = Registro(tmp_path / "trace.csv", consola=False)
    try:
        sensors, actuators = crear_dispositivos()
        control = Controlador(sensors, actuators, VisionSimulada(), trace)
        sample = dict(tiempo=0, IR1=3000, IR2=100, IR6=3000, IR7=3000,
                      SP=0, bloqueado="", emergencia="0", etiqueta_demo="sin_etiqueta")
        control.actualizar(sample)
        result = inspect_label(draw_box())
        control.actualizar(sample | {"tiempo": 1, "inspection": result})
        assert control.estado == "RECHAZADO"
        assert control.inspection == result
        assert actuators["AL"].estado == "DETENIDO"
    finally:
        trace.cerrar()


def test_evaluate_decodes_an_image_and_reports_its_outcome(tmp_path):
    from autopack.evaluate import evaluate

    path = tmp_path / "missing.png"
    assert cv2.imwrite(str(path), draw_box())
    report = evaluate([{"path": path, "condition": "fixture", "image": path.name,
                        "defect": "missing_label", "color": "sin_etiqueta"}])
    defect = report["hsv_defect"]["overall"]
    assert defect["matrix"]["missing_label"]["missing_label"] == 1
    assert defect["false_accept_rate"] == 0
