from fastapi import FastAPI, Request, Depends, Form, Response, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from passlib.hash import bcrypt
from email_validator import validate_email, EmailNotValidError
from pathlib import Path
import shutil

from .db import Base, engine, get_db
from .models import User, Place, Vote
from .auth import set_session, clear_session, get_user_id

app = FastAPI(title="Limbo")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
Base.metadata.create_all(bind=engine)

def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = get_user_id(request)
    return db.get(User, uid) if uid else None

@app.get("/")
def home(request: Request, user: User | None = Depends(current_user)):
    return templates.TemplateResponse("index.html", {"request": request, "user": user})

@app.get("/swipe")
def swipe(request: Request, user: User | None = Depends(current_user)):
    return templates.TemplateResponse("swipe.html", {"request": request, "user": user})

@app.get("/add")
def add_place_page(request: Request, user: User | None = Depends(current_user)):
    if not user:
        return templates.TemplateResponse("login.html", {"request": request, "user": None})
    return templates.TemplateResponse("add.html", {"request": request, "user": user})

@app.get("/pricing")
def pricing(request: Request, user: User | None = Depends(current_user)):
    return templates.TemplateResponse("pricing.html", {"request": request, "user": user})

@app.get("/faq")
def faq(request: Request, user: User | None = Depends(current_user)):
    return templates.TemplateResponse("faq.html", {"request": request, "user": user})

@app.get("/account")
def account(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    if not user:
        return templates.TemplateResponse("login.html", {"request": request, "user": None})
    liked_ids = [v.place_id for v in db.scalars(select(Vote).where(Vote.user_id==user.id, Vote.value==1)).all()]
    liked = db.scalars(select(Place).where(Place.id.in_(liked_ids))).all() if liked_ids else []
    return templates.TemplateResponse("account.html", {"request": request, "user": user, "liked": liked})

@app.get("/login")
def login_page(request: Request, user: User | None = Depends(current_user)):
    return templates.TemplateResponse("login.html", {"request": request, "user": user})

@app.get("/register")
def register_page(request: Request, user: User | None = Depends(current_user)):
    return templates.TemplateResponse("register.html", {"request": request, "user": user})

@app.post("/register")
def register(response: Response, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    try:
        validate_email(email)
    except EmailNotValidError:
        return {"ok": False, "error": "Неверный email"}
    if db.scalar(select(User).where(User.email==email)):
        return {"ok": False, "error": "Пользователь уже существует"}
    user = User(email=email, password_hash=bcrypt.hash(password))
    db.add(user); db.commit(); db.refresh(user)
    set_session(response, user.id)
    return {"ok": True}

@app.post("/login")
def login(response: Response, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email==email))
    if not user or not bcrypt.verify(password, user.password_hash):
        return {"ok": False, "error": "Неверный email или пароль"}
    set_session(response, user.id)
    return {"ok": True}

@app.post("/logout")
def logout(response: Response):
    clear_session(response)
    return {"ok": True}

@app.post("/account/plan")
def change_plan(new_plan: str = Form(...), db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    if not user:
        return {"ok": False}
    if new_plan not in ("free", "pro"):
        return {"ok": False}
    user.plan = new_plan
    db.commit()
    return {"ok": True}

@app.get("/api/next_place")
def api_next_place(city: str = "", db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    voted_ids = []
    if user:
        voted_ids = [pid for (pid,) in db.execute(select(Vote.place_id).where(Vote.user_id==user.id))]
    q = select(Place).where(~Place.id.in_(voted_ids))
    if city and city.lower() not in ("все", "все города", "все городa"):
        q = q.where(Place.city == city)
    order_fn = func.random() if engine.dialect.name == "sqlite" else func.rand()
    q = q.order_by(order_fn).limit(1)
    place = db.scalars(q).first()
    if not place:
        if not db.scalar(select(Place).limit(1)):
            seed = [
                Place(title="Романтичная набережная", city="Москва", address="Берег реки", description="Прогулка у воды с вечерними огнями.", image_path="/static/assets/seed1.jpg", lat=55.751244, lon=37.618423, is_seed=True),
                Place(title="Смотровая площадка", city="Санкт‑Петербург", address="Панорамный вид", description="Закат и город как на ладони.", image_path="/static/assets/seed2.jpg", lat=59.939095, lon=30.315868, is_seed=True)
            ]
            db.add_all(seed); db.commit()
            place = db.scalars(select(Place).limit(1)).first()
        else:
            return {"place": None}
    return {"place": {"id": place.id, "title": place.title, "city": place.city, "address": place.address, "description": place.description, "image_path": place.image_path, "lat": place.lat, "lon": place.lon, "generated": False}}

@app.post("/api/vote")
def api_vote(place_id: int = Form(...), value: int = Form(...), db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    if not user:
        return {"ok": True}
    value = 1 if int(value) == 1 else -1
    existing = db.scalar(select(Vote).where(Vote.user_id==user.id, Vote.place_id==place_id))
    if existing:
        existing.value = value
    else:
        db.add(Vote(user_id=user.id, place_id=place_id, value=value))
    db.commit()
    return {"ok": True}

@app.post("/places/add")
def add_place_upload(title: str = Form(...), city: str = Form(...), address: str = Form(""), description: str = Form(""), lat: float | None = Form(None), lon: float | None = Form(None), photo: UploadFile | None = File(None), db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    if not user:
        return {"ok": False, "error": "auth"}
    img_path = ""
    if photo and photo.filename:
        uploads = Path("app/static/uploads"); uploads.mkdir(parents=True, exist_ok=True)
        dest = uploads / f"place_{user.id}_{title[:24].replace(' ','_')}{Path(photo.filename).suffix or '.jpg'}"
        with dest.open("wb") as f:
            shutil.copyfileobj(photo.file, f)
        img_path = "/static/uploads/" + dest.name
    p = Place(title=title.strip(), city=city.strip(), address=address.strip(), description=description.strip(), lat=lat, lon=lon, image_path=img_path)
    db.add(p); db.commit(); db.refresh(p)
    return {"ok": True, "id": p.id}
