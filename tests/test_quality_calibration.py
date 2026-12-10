import json
import pytest

from autopack.calibracion import Calibracion


def test_quality_calibration_isolated_from_box_classifier_and_has_examples(tmp_path):
    boxes = Calibracion(tmp_path)
    quality = Calibracion(tmp_path, perfil="calidad")

    assert quality.carpeta != boxes.carpeta
    assert quality.puntero != boxes.puntero
    assert quality.categorias() == {
        "conforme": "Caja conforme",
        "caja_danada": "Caja dañada",
        "sellado_defectuoso": "Sellado deficiente",
    }
    assert "conforme" not in boxes.categorias()

    quality.categoria({"id": "cinta_abierta", "nombre": "Cinta abierta"})
    assert "cinta_abierta" in quality.categorias()
    assert "cinta_abierta" not in boxes.categorias()
    quality.eliminar_categoria({"id": "cinta_abierta"})
    assert "cinta_abierta" not in quality.categorias()
    with pytest.raises(ValueError, match="Conforme"):
        quality.eliminar_categoria({"id": "conforme"})


def test_quality_classifier_candidate_fails_closed_when_validation_is_weak(tmp_path):
    calibration = Calibracion(tmp_path, perfil="calidad")
    version = "a" * 32
    candidate = calibration.versiones / version
    candidate.mkdir(parents=True)
    (candidate / "keras_model.h5").write_bytes(b"candidate")
    calibration.trabajo.update(
        fase="terminado", candidato=version,
        validacion={"accuracy": 0.79, "tasa_falsa_conformidad": 0.0},
    )

    with pytest.raises(ValueError, match="80 %"):
        calibration.aplicar()
    assert not calibration.puntero.exists()

    calibration.trabajo["validacion"] = {"accuracy": 1.0, "tasa_falsa_conformidad": 0.0}
    calibration.aplicar()
    assert json.loads(calibration.puntero.read_text(encoding="utf-8")) == {"version": version}


def test_quality_training_requires_conforming_and_defect_images(tmp_path):
    calibration = Calibracion(tmp_path, perfil="calidad")
    calibration.categoria({"id": "cinta_abierta", "nombre": "Cinta abierta"})
    for category in calibration.categorias():
        directory = calibration.carpeta / "imagenes" / category
        directory.mkdir(parents=True)
        for image_index in range(5):
            (directory / f"{image_index}.jpg").write_bytes(b"isolated training fixture")

    epochs, batch, rate, categories = calibration.parametros({"epocas": 1, "lote": 4, "tasa": 0.001})
    assert (epochs, batch, rate) == (1, 4, 0.001)
    assert "conforme" in categories and "cinta_abierta" in categories


def test_quality_calibration_status_reports_vision_runtime(tmp_path):
    import importlib.util

    from servidor_hmi import crear_servidor
    from threading import Thread
    from urllib.request import urlopen

    server, system, stop, lock = crear_servidor(0, tmp_path, calibration_base=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/calibracion/calidad", timeout=3) as response:
            state = json.load(response)
        assert state["perfil"] == "calidad"
        assert state["vision_disponible"] == (importlib.util.find_spec("tensorflow") is not None)
        assert {category["id"] for category in state["categorias"]} == {
            "conforme", "caja_danada", "sellado_defectuoso",
        }
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_quality_category_api_returns_the_quality_profile_state(tmp_path):
    from threading import Thread
    from urllib.request import Request, urlopen

    from servidor_hmi import crear_servidor

    server, system, stop, lock = crear_servidor(0, tmp_path, calibration_base=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/calibracion", timeout=3) as response:
            box_state = json.load(response)
        assert box_state["perfil"] == "producto"
        assert {category["id"] for category in box_state["categorias"]} == {
            "rojo", "azul", "verde", "sin_etiqueta", "nada",
        }
        request = Request(
            f"http://127.0.0.1:{server.server_port}/api/calibracion/calidad/categoria",
            data=json.dumps({"id": "caja_humeda", "nombre": "Caja húmeda"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=3) as response:
            state = json.load(response)
        assert state["perfil"] == "calidad"
        assert {category["id"] for category in state["categorias"]} == {
            "conforme", "caja_danada", "sellado_defectuoso", "caja_humeda",
        }
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/calibracion", timeout=3) as response:
            box_state = json.load(response)
        assert {category["id"] for category in box_state["categorias"]} == {
            "rojo", "azul", "verde", "sin_etiqueta", "nada",
        }
    finally:
        server.shutdown()
        stop.set()
        with lock:
            system.cerrar()
        server.server_close()
        thread.join(timeout=3)


def test_quality_classifier_fail_closed_and_preserves_existing_geometry_checks():
    from autopack.quality import Inspection
    from autopack.quality_vision import inspection_from_prediction

    accepted = Inspection("accept", "within_tolerance", "rojo", "hsv-geometry-1")
    defect = inspection_from_prediction(accepted, "caja_danada", 0.97, "quality-test")
    assert (defect.decision, defect.reason, defect.version) == (
        "reject", "custom_defect:caja_danada", "quality-test",
    )

    uncertain = inspection_from_prediction(accepted, "sellado_defectuoso", 0.61, "quality-test")
    assert (uncertain.decision, uncertain.reason) == ("review", "quality_uncertain")

    prior_reject = Inspection("reject", "misplaced_label", "azul", "hsv-geometry-1")
    normal = inspection_from_prediction(prior_reject, "conforme", 0.99, "quality-test")
    assert normal == prior_reject
