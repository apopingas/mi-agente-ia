use serde::Serialize;
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;
use tauri::{AppHandle, State};
use tauri_plugin_dialog::DialogExt;

pub struct AppState {
    pub workspace_dir: Mutex<Option<PathBuf>>,
}

#[derive(Serialize)]
pub struct FileEntry {
    pub name: String,
    pub path: String,
    pub entry_type: String,
}

#[derive(Serialize)]
pub struct CommandResponse {
    pub ok: bool,
    pub exit_code: Option<i32>,
    pub stdout: String,
    pub stderr: String,
    pub requires_confirmation: bool,
    pub reason: Option<String>,
}

pub fn is_destructive_command(command: &str) -> Option<String> {
    let lower = command.to_lowercase();
    let patterns = [
        ("rm ", "Eliminación de archivos (rm)"),
        ("rm\t", "Eliminación de archivos (rm)"),
        ("rmdir", "Eliminación de directorio (rmdir)"),
        ("del ", "Eliminación de archivos (del)"),
        ("remove-item", "Eliminación de archivos (Remove-Item)"),
        ("mkfs", "Formateo de sistema de archivos (mkfs)"),
        ("format ", "Formateo de disco (format)"),
        ("dd ", "Escritura directa de disco (dd)"),
        ("shutdown", "Apagado del sistema (shutdown)"),
        ("reboot", "Reinicio del sistema (reboot)"),
        ("chmod -r", "Cambio recursivo de permisos (chmod -R)"),
        ("chown -r", "Cambio recursivo de propietario (chown -R)"),
        ("> /dev/", "Escritura directa a dispositivo (/dev/)"),
    ];

    for (pat, reason) in patterns {
        if lower.contains(pat) {
            return Some(reason.to_string());
        }
    }
    None
}

pub fn resolve_safe_path(workspace: &Path, input: &str) -> Result<PathBuf, String> {
    let canonical_ws = workspace
        .canonicalize()
        .map_err(|e| format!("No se pudo acceder al Workspace: {e}"))?;

    let raw = Path::new(input);
    let candidate = if raw.is_absolute() {
        raw.to_path_buf()
    } else {
        canonical_ws.join(raw)
    };

    // Normalizar componentes sin requerir que el archivo exista todavía
    let mut normalized = PathBuf::new();
    for comp in candidate.components() {
        match comp {
            Component::ParentDir => {
                if !normalized.pop() {
                    return Err("Ruta inválida fuera del Workspace.".to_string());
                }
            }
            Component::CurDir => {}
            other => normalized.push(other.as_os_str()),
        }
    }

    if !normalized.starts_with(&canonical_ws) {
        return Err("Acceso denegado: la ruta está fuera de la carpeta Workspace autorizada.".to_string());
    }

    Ok(normalized)
}

fn get_authorized_workspace(state: &State<AppState>) -> Result<PathBuf, String> {
    let guard = state.workspace_dir.lock().map_err(|e| e.to_string())?;
    guard
        .clone()
        .ok_or_else(|| "No hay una carpeta Workspace seleccionada. Selecciona una carpeta primero.".to_string())
}

#[tauri::command]
fn get_workspace_dir(state: State<AppState>) -> Result<Option<String>, String> {
    let guard = state.workspace_dir.lock().map_err(|e| e.to_string())?;
    Ok(guard.as_ref().map(|p| p.to_string_lossy().to_string()))
}

#[tauri::command]
fn set_workspace_dir(path: String, state: State<AppState>) -> Result<String, String> {
    let pb = PathBuf::from(&path);
    if !pb.is_dir() {
        return Err("La ruta seleccionada no es un directorio válido.".to_string());
    }
    let canonical = pb.canonicalize().map_err(|e| e.to_string())?;
    let mut guard = state.workspace_dir.lock().map_err(|e| e.to_string())?;
    *guard = Some(canonical.clone());
    Ok(canonical.to_string_lossy().to_string())
}

#[tauri::command]
async fn select_workspace_dir(app: AppHandle, state: State<'_, AppState>) -> Result<Option<String>, String> {
    let folder = app.dialog().file().blocking_pick_folder();
    match folder {
        Some(file_path) => {
            let pb = file_path
                .into_path()
                .map_err(|e| format!("No se pudo convertir la ruta: {e}"))?;
            let canonical = pb.canonicalize().map_err(|e| e.to_string())?;
            let mut guard = state.workspace_dir.lock().map_err(|e| e.to_string())?;
            *guard = Some(canonical.clone());
            Ok(Some(canonical.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

#[tauri::command]
fn local_read_file(path: String, state: State<AppState>) -> Result<String, String> {
    let ws = get_authorized_workspace(&state)?;
    let target = resolve_safe_path(&ws, &path)?;
    fs::read_to_string(&target).map_err(|e| format!("Error al leer {}: {e}", target.display()))
}

#[tauri::command]
fn local_write_file(path: String, content: String, state: State<AppState>) -> Result<usize, String> {
    let ws = get_authorized_workspace(&state)?;
    let target = resolve_safe_path(&ws, &path)?;
    if let Some(parent) = target.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("Error al crear carpeta padre: {e}"))?;
    }
    let bytes = content.len();
    fs::write(&target, content).map_err(|e| format!("Error al escribir {}: {e}", target.display()))?;
    Ok(bytes)
}

#[tauri::command]
fn local_list_files(dir: Option<String>, state: State<AppState>) -> Result<Vec<FileEntry>, String> {
    let ws = get_authorized_workspace(&state)?;
    let target = resolve_safe_path(&ws, dir.as_deref().unwrap_or("."))?;
    let entries = fs::read_dir(&target).map_err(|e| format!("Error al listar {}: {e}", target.display()))?;

    let mut result = Vec::new();
    for entry in entries.flatten() {
        let path = entry.path();
        let entry_type = if path.is_dir() { "dir" } else { "file" };
        result.push(FileEntry {
            name: entry.file_name().to_string_lossy().to_string(),
            path: path.to_string_lossy().to_string(),
            entry_type: entry_type.to_string(),
        });
    }
    Ok(result)
}

#[tauri::command]
fn local_run_bash(command: String, confirmed: bool, state: State<AppState>) -> Result<CommandResponse, String> {
    let ws = get_authorized_workspace(&state)?;

    if !confirmed {
        if let Some(reason) = is_destructive_command(&command) {
            return Ok(CommandResponse {
                ok: false,
                exit_code: None,
                stdout: String::new(),
                stderr: String::new(),
                requires_confirmation: true,
                reason: Some(reason),
            });
        }
    }

    let output = if cfg!(target_os = "windows") {
        Command::new("powershell")
            .args(["-NoProfile", "-Command", &command])
            .current_dir(&ws)
            .output()
    } else {
        Command::new("bash")
            .args(["-c", &command])
            .current_dir(&ws)
            .output()
    }
    .map_err(|e| format!("Error al ejecutar comando: {e}"))?;

    Ok(CommandResponse {
        ok: output.status.success(),
        exit_code: output.status.code(),
        stdout: String::from_utf8_lossy(&output.stdout).to_string(),
        stderr: String::from_utf8_lossy(&output.stderr).to_string(),
        requires_confirmation: false,
        reason: None,
    })
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(AppState {
            workspace_dir: Mutex::new(None),
        })
        .invoke_handler(tauri::generate_handler![
            get_workspace_dir,
            set_workspace_dir,
            select_workspace_dir,
            local_read_file,
            local_write_file,
            local_list_files,
            local_run_bash,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_destructive_commands() {
        assert!(is_destructive_command("rm -rf ./tmp").is_some());
        assert!(is_destructive_command("Remove-Item -Recurse C:\\test").is_some());
        assert!(is_destructive_command("ls -la").is_none());
        assert!(is_destructive_command("python3 script.py").is_none());
    }

    #[test]
    fn blocks_path_traversal_outside_workspace() {
        let ws = std::env::temp_dir();
        assert!(resolve_safe_path(&ws, "archivo.txt").is_ok());
        assert!(resolve_safe_path(&ws, "../../etc/passwd").is_err());
    }
}
