"""A government id typed after the form closed reopens the stopped job, once, and never appears in its result."""
import json
import core, form_qa, pytest, selected_apply as sa
from test_answered_requeue import env, stop, last_task, eligible, URL  # noqa: F401
@pytest.mark.parametrize("way", ["list", "late"])
def test_a_late_id_reopens_the_job(env, way):
    stop(fields=("PAN Card Number",))
    assert sa.requeue_answered_jobs() == []
    for n in range(2):
        if way == "list":
            form_qa.record_unanswered("PAN Card Number", [], "Acme", location="Pune, India", job_url=URL)
            assert form_qa.save_answer(form_qa.pending()[0]["id"], "ABCDE1234F")
        else:
            assert form_qa.give_once("PAN Card Number", "ABCDE1234F", "Acme", "Pune, India", URL)
        if n:
            break
        assert sa.requeue_answered_jobs() == [1]
        state, result = last_task()
        assert state == "retryable" and "ABCDE1234F" not in json.dumps(result) and eligible(env) == [1]
        assert form_qa.take_once("PAN Card Number", "Acme", "Pune, India", URL) == "ABCDE1234F"
        assert sa.requeue_answered_jobs() == []
