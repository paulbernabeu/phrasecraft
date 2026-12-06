// Native shell of PhraseCraft (Serato companion, Apple silicon): starts the embedded engine, opens it in a window,
// stops the analysis and the engine on quit. Tracks come from Serato's crates only (no manual import).
// The live automix engine (Rust) will live here later.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use std::{io::{Read, Write}, net::{TcpListener, TcpStream}, process::{Child, Command}, sync::{Mutex, OnceLock}, thread, time::Duration};
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder, WindowEvent};

static ADDR: OnceLock<String> = OnceLock::new();
fn addr() -> &'static str { ADDR.get().map(|s| s.as_str()).unwrap_or("127.0.0.1:8765") }
struct Server(Mutex<Option<Child>>);

fn port() -> String { addr().rsplit(':').next().unwrap_or("8765").to_string() }

fn up() -> bool { TcpStream::connect(addr()).is_ok() }

/// is a PhraseCraft engine answering on this port? (another program may use it)
fn is_ours(a: &str) -> bool {
    let Ok(mut s) = TcpStream::connect_timeout(&a.parse().unwrap(), Duration::from_millis(300)) else { return false };
    let _ = s.set_read_timeout(Some(Duration::from_secs(2)));
    let _ = write!(s, "GET /api/version HTTP/1.1\r\nHost: {a}\r\nConnection: close\r\n\r\n");
    let mut b = String::new(); let _ = s.read_to_string(&mut b);
    b.contains("\"app\": \"PhraseCraft\"")
}

/// port 8765, or the next free one if another program holds it; Some(true) = our engine already runs there
fn pick_port() -> (String, bool) {
    for p in 8765..8785 {
        let a = format!("127.0.0.1:{p}");
        if is_ours(&a) { return (a, true); }
        if TcpListener::bind(&a).is_ok() { return (a, false); }
    }
    ("127.0.0.1:8765".into(), false)
}

/// Engine = Python + code + model weights shipped INSIDE the app (Contents/Resources/engine); in development
/// (no bundled engine) the repo's phrasecraft/.venv is used. Logs: ~/Music/PhraseCraft/Journaux/serveur.log ($PHRASECRAFT_DATA/Journaux if set)
fn start_engine(app: &tauri::App) -> Result<Child, Box<dyn std::error::Error>> {
    let home = std::env::var("HOME")?;
    let data = std::env::var("PHRASECRAFT_DATA").unwrap_or(format!("{home}/Music/PhraseCraft"));   // test runs: another data folder
    let logs = format!("{data}/Journaux");
    std::fs::create_dir_all(&logs)?;
    let log = std::fs::File::create(format!("{logs}/serveur.log"))?;
    let eng = app.path().resource_dir()?.join("engine");
    let mut cmd;
    if eng.join("python/bin/python3").exists() {
        let code = eng.join("code/phrasecraft");
        cmd = Command::new(eng.join("python/bin/python3"));
        cmd.arg(code.join("app/server.py")).arg(port()).current_dir(&code)
            .env("HF_HUB_CACHE", eng.join("models/hf")).env("HF_HUB_OFFLINE", "1")
            .env("PYTHONNOUSERSITE", "1").env("PYTHONDONTWRITEBYTECODE", "1");
    } else {
        let base = project_dir()?;
        cmd = Command::new(format!("{base}/.venv/bin/python"));
        cmd.arg(format!("{base}/app/server.py")).arg(port()).current_dir(&base);
    }
    cmd.env("PHRASECRAFT_PARENT", std::process::id().to_string());     // engine exits if the app disappears
    Ok(cmd.stdout(log.try_clone()?).stderr(log).spawn()?)
}

/// engine folder (development only, no bundled engine): $PHRASECRAFT_HOME, else the source tree this shell was built from
fn project_dir() -> Result<String, Box<dyn std::error::Error>> {
    let mut roots: Vec<String> = std::env::var("PHRASECRAFT_HOME").ok().into_iter().collect();
    #[cfg(debug_assertions)]                                                       // dev builds only: no build path in the app
    roots.push(concat!(env!("CARGO_MANIFEST_DIR"), "/../../../..").to_string());   // app/tauri/src-tauri -> repo
    for r in roots {
        let t = format!("{r}/phrasecraft");
        if std::path::Path::new(&format!("{t}/app/server.py")).exists() { return Ok(t); }
    }
    Err("dossier du moteur PhraseCraft introuvable (variable PHRASECRAFT_HOME)".into())
}

fn post(path: &str, body: &str) {
    if let Ok(mut s) = TcpStream::connect(addr()) {
        let _ = write!(s, "POST {path} HTTP/1.1\r\nHost: {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", addr(), body.len());
        let _ = s.flush();
        thread::sleep(Duration::from_millis(50));
    }
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let (a, ours) = pick_port();
            let _ = ADDR.set(a);
            let child = if ours { None } else { Some(start_engine(app)?) };
            app.manage(Server(Mutex::new(child)));
            for _ in 0..150 { if up() { break; } thread::sleep(Duration::from_millis(100)); }
            WebviewWindowBuilder::new(app, "main", WebviewUrl::External(format!("http://{}", addr()).parse()?))
                .title("PhraseCraft").disable_drag_drop_handler().inner_size(1280.0, 820.0).min_inner_size(900.0, 600.0).build()?;
            Ok(())
        })
        .on_window_event(|w, e| match e {
            WindowEvent::Destroyed => {
                if let Some(mut c) = w.state::<Server>().0.lock().unwrap().take() {
                    post("/api/stop", "{}");
                    let _ = c.kill();
                }
            }
            _ => {}
        })
        .run(tauri::generate_context!())
        .expect("erreur au lancement");
}
