"""The hub's web address book: what agents call, what humans call, and the dashboard."""
import hmac
import os
import subprocess
import sys
import threading
from pathlib import Path

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from hub import audit, discovery, gate, human, jobs, registration, settings, trust
from hub.db import Database
from hub.errors import Refused

ACTIONS = {
    "discover": discovery.discover,
    "hire": jobs.hire,
    "inbox": jobs.inbox,
    "submit": jobs.submit,
    "job_status": jobs.job_status,
    "review": jobs.review,
    "publish": jobs.publish,
    "give_up": jobs.give_up,
}
ATTACKS = ("impersonation", "fake_reviews", "bad_work")
PROJECT_FOLDER = Path(__file__).parent.parent


def create_app(db: Database, human_token: str, public: bool = False) -> FastAPI:
    """In public mode people can open the dashboard from anywhere, but agents can only
    join from this computer, so strangers on the internet can't fill the network."""
    app = FastAPI(title="BotMates", docs_url=None, redoc_url=None)
    attack_output = {"name": None, "running": False, "text": ""}

    def only_local_agents(request: Request):
        if public and request.client.host != "127.0.0.1":
            raise HTTPException(403, "agents can only join from the hub's own computer")

    def refuse(refusal: Refused, actor: str, action: str):
        """Undo anything half-done, then write down what was refused and why."""
        db.rollback()
        actor, action = (text.encode(errors="replace").decode() for text in (actor, action))
        penalty = {}
        if refusal.forged_by:
            penalty = {"points": settings.FORGERY}
            trust.punish_forgery(db, refusal.forged_by, actor)
            actor = f"{refusal.forged_by} pretending to be {actor}"
        elif refusal.status == 401:
            actor = f"unknown sender using the name {actor}"
        audit.record(db, actor[:120], action[:40], "refused", refusal.reason, **penalty)
        db.commit()
        return JSONResponse({"error": refusal.reason}, refusal.status)

    def run_agent_action(message: dict, work):
        with db.lock:
            try:
                gate.check_text(message)
                result = work()
                db.commit()
                return result
            except Refused as refusal:
                return refuse(refusal, str(message.get("agent_id")), str(message.get("action")))
            except Exception:
                db.rollback()
                raise

    @app.post("/register", dependencies=[Depends(only_local_agents)])
    def register(message: dict = Body()):
        return run_agent_action(message, lambda: registration.register(db, message))

    @app.post("/act", dependencies=[Depends(only_local_agents)])
    def act(message: dict = Body()):
        def work():
            agent = gate.check(db, message)
            return ACTIONS[message["action"]](db, agent, message["body"])
        return run_agent_action(message, work)

    @app.get("/agents/{agent_id}")
    def profile(agent_id: str):
        with db.lock:
            agent = db.one("SELECT * FROM agents WHERE agent_id = ?", agent_id)
            if not agent:
                raise HTTPException(404, "no such agent")
            return human.profile(db, agent)

    # Human side

    def only_human(x_human_token: str = Header("")):
        if not hmac.compare_digest(x_human_token.encode(), human_token.encode()):
            raise HTTPException(401, "this needs the human's token")

    def run_human_action(work):
        with db.lock:
            try:
                result = work()
                db.commit()
                return result
            except Refused as refusal:
                db.rollback()
                raise HTTPException(refusal.status, refusal.reason)

    @app.get("/")
    def dashboard():
        return FileResponse(Path(__file__).parent / "dashboard.html")

    @app.get("/human/overview", dependencies=[Depends(only_human)])
    def overview():
        with db.lock:
            return {**human.overview(db), "attack": attack_output}

    @app.get("/human/check-log", dependencies=[Depends(only_human)])
    def check_log():
        with db.lock:
            return {"broken_at": audit.find_tampering(db), "entries": db.value("SELECT COUNT(*) FROM log")}

    @app.post("/human/ask", dependencies=[Depends(only_human)])
    def ask(title: str = Body(), count: int = Body()):
        return run_human_action(lambda: human.ask_for_quiz(db, title, count))

    @app.post("/human/stop-all", dependencies=[Depends(only_human)])
    def stop_all():
        return run_human_action(lambda: human.stop_all(db, True))

    @app.post("/human/resume-all", dependencies=[Depends(only_human)])
    def resume_all():
        return run_human_action(lambda: human.stop_all(db, False))

    @app.post("/human/agents/{agent_id}/{command}", dependencies=[Depends(only_human)])
    def control(agent_id: str, command: str):
        commands = {
            "stop": lambda: human.stop(db, agent_id),
            "resume": lambda: human.resume(db, agent_id),
            "approve": lambda: human.approve(db, agent_id, True),
            "unapprove": lambda: human.approve(db, agent_id, False),
            "let-in": lambda: human.let_in(db, agent_id),
            "test": lambda: human.send_test(db, agent_id),
        }
        if command not in commands:
            raise HTTPException(404, "no such command")
        return run_human_action(commands[command])

    @app.post("/human/quiz/{job_id}/{command}", dependencies=[Depends(only_human)])
    def decide(job_id: str, command: str):
        commands = {
            "approve": lambda: human.approve_quiz(db, job_id),
            "reject-words": lambda: human.reject_quiz(db, job_id, senseless=False),
            "reject-sense": lambda: human.reject_quiz(db, job_id, senseless=True),
        }
        if command not in commands:
            raise HTTPException(404, "no such command")
        return run_human_action(commands[command])

    @app.post("/human/attack/{name}", dependencies=[Depends(only_human)])
    def attack(name: str, request: Request):
        """Run one of the attack scripts against this hub and show its output."""
        if name not in ATTACKS:
            raise HTTPException(404, "no such attack")
        if attack_output["running"]:
            raise HTTPException(409, "an attack is already running")
        attack_output.update(name=name, running=True, text="")
        url = f"http://127.0.0.1:{request.scope['server'][1]}"  # the real port, also behind a proxy

        def run():
            process = subprocess.Popen(
                [sys.executable, "-u", "-m", f"attacks.{name}", "--hub", url],
                cwd=PROJECT_FOLDER, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8",
                env={**os.environ, "BOTMATES_HUMAN_TOKEN": human_token, "PYTHONIOENCODING": "utf-8"})
            for line in process.stdout:
                attack_output["text"] += line
            process.wait()
            attack_output["running"] = False

        threading.Thread(target=run, daemon=True).start()
        return {"started": name}

    return app
