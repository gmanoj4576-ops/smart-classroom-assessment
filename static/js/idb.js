/**
 * IndexedDB offline exam caching & pending answer/telemetry sync queue.
 * Ensures resilience against brief network drops and lays the foundation
 * for offline/LAN examination sync.
 */

const DB_NAME = "aurelia_offline_exam_db";
const DB_VERSION = 1;

function openDb() {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in window)) {
      reject(new Error("IndexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains("exam_bundles")) {
        db.createObjectStore("exam_bundles", { keyPath: "attemptId" });
      }
      if (!db.objectStoreNames.contains("pending_sync")) {
        db.createObjectStore("pending_sync", { keyPath: "attemptId" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function cacheExamBundle(attemptId, bundle) {
  try {
    const db = await openDb();
    const tx = db.transaction("exam_bundles", "readwrite");
    tx.objectStore("exam_bundles").put({
      attemptId,
      bundle,
      cachedAt: new Date().toISOString(),
    });
  } catch (_) {
    // Graceful degradation if IndexedDB is blocked in private mode
  }
}

export async function queuePendingAnswers(attemptId, payload) {
  try {
    const db = await openDb();
    const tx = db.transaction("pending_sync", "readwrite");
    tx.objectStore("pending_sync").put({
      attemptId,
      ...payload,
      queuedAt: new Date().toISOString(),
    });
  } catch (_) {}
}

export async function getPendingAnswers(attemptId) {
  try {
    const db = await openDb();
    return await new Promise((resolve) => {
      const tx = db.transaction("pending_sync", "readonly");
      const req = tx.objectStore("pending_sync").get(attemptId);
      req.onsuccess = () => resolve(req.result || null);
      req.onerror = () => resolve(null);
    });
  } catch (_) {
    return null;
  }
}

export async function clearPendingAnswers(attemptId) {
  try {
    const db = await openDb();
    const tx = db.transaction("pending_sync", "readwrite");
    tx.objectStore("pending_sync").delete(attemptId);
  } catch (_) {}
}
