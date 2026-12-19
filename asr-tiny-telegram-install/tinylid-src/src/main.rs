//! Bridge between the Shield LID HTTP API (Python/FastAPI) and tinylid.
//!
//! One tab-separated command per line on stdin, one JSON line per command on stdout.
//! No external crates: JSON is written by hand.
//!
//! Commands:
//!   hello
//!   load   <tinylid.bin>
//!   detect <raw_f32le_16k_mono> <langs_csv> <top_n>
//!   langs
//!   quit

use std::io::{self, BufRead, Write};
use std::process::exit;

use tinylid::Mode;

fn num(v: f32) -> String {
    if !v.is_finite() {
        return "0".to_string();
    }
    let mut s = format!("{v:.6}");
    if s.contains('.') {
        while s.ends_with('0') {
            s.pop();
        }
        if s.ends_with('.') {
            s.pop();
        }
    }
    if s.is_empty() || s == "-" {
        s = "0".to_string();
    }
    s
}

fn esc(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 2);
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o
}

fn send(line: &str) {
    let mut out = io::stdout().lock();
    if writeln!(out, "{line}").and_then(|_| out.flush()).is_err() {
        exit(0);
    }
}

fn ok(body: &str) {
    send(&format!("{{\"ok\":true{body}}}"));
}

fn fail(msg: impl std::fmt::Display) {
    send(&format!("{{\"ok\":false,\"error\":\"{}\"}}", esc(&msg.to_string())));
}

fn read_pcm(path: &str) -> Result<Vec<f32>, String> {
    let b = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if b.len() % 4 != 0 {
        return Err(format!("{path}: size {} is not a multiple of 4 (raw float32le expected)", b.len()));
    }
    Ok(b.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect())
}

fn main() {
    let stdin = io::stdin();
    let mut lid: Option<tinylid::Model> = None;

    for line in stdin.lock().lines() {
        let line = match line {
            Ok(l) => l,
            Err(_) => break,
        };
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        let f: Vec<&str> = line.split('\t').collect();
        match f[0] {
            "hello" => ok(",\"protocol\":1,\"engine\":\"tinylid\",\"sample_rate\":16000"),
            "quit" => {
                ok("");
                break;
            }
            "load" => {
                if f.len() < 2 {
                    fail("load: expected <tinylid.bin>");
                    continue;
                }
                let path = f[1];
                let bytes = match std::fs::read(path) {
                    Ok(b) => b,
                    Err(e) => {
                        fail(format!("{path}: {e}"));
                        continue;
                    }
                };
                match tinylid::Model::from_bytes(&bytes) {
                    Ok(m) => {
                        let langs: Vec<String> = m.languages().iter().map(|s| format!("\"{}\"", esc(s))).collect();
                        let n = langs.len();
                        lid = Some(m);
                        ok(&format!(",\"langs\":[{}],\"count\":{n}", langs.join(",")));
                    }
                    Err(e) => fail(format!("{path}: {e}")),
                }
            }
            "langs" => match &lid {
                Some(m) => {
                    let langs: Vec<String> = m.languages().iter().map(|s| format!("\"{}\"", esc(s))).collect();
                    let n = langs.len();
                    ok(&format!(",\"langs\":[{}],\"count\":{n}", langs.join(",")));
                }
                None => fail("model is not loaded"),
            },
            "detect" => {
                if f.len() < 4 {
                    fail("detect: expected <pcm.f32> <langs_csv> <top_n>");
                    continue;
                }
                let Some(m) = &lid else {
                    fail("model is not loaded");
                    continue;
                };
                let audio = match read_pcm(f[1]) {
                    Ok(a) => a,
                    Err(e) => {
                        fail(e);
                        continue;
                    }
                };
                let samples = audio.len();
                if samples == 0 {
                    fail("empty audio");
                    continue;
                }
                let allowed: Vec<&str> = f[2].split(',').map(str::trim).filter(|s| !s.is_empty()).collect();
                let top_n: usize = f[3].parse().unwrap_or(10);
                let probs = m.predict(&audio, Mode::Fast);
                let probs = if allowed.is_empty() { probs } else { m.restrict(&probs, &allowed) };
                // `top` sorts the whole vocabulary; keep every non-zero entry in order.
                let top = m.top(&probs, probs.len());
                let items: Vec<String> = top
                    .iter()
                    .filter(|&(_, p)| *p > 0.0)
                    .take(top_n.max(1))
                    .map(|(code, p)| format!("{{\"code\":\"{}\",\"p\":{}}}", esc(code), num(*p)))
                    .collect();
                ok(&format!(",\"samples\":{samples},\"top\":[{}]", items.join(",")));
            }
            other => fail(format!("unknown command '{other}'")),
        }
    }
}
