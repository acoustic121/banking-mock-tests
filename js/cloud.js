// Optional Firebase sync: Google sign-in + Firestore (users/{uid}/attempts/{attemptId}).
import { firebaseConfig } from './firebase-config.js';

export const cloudEnabled = !!(firebaseConfig && firebaseConfig.apiKey && firebaseConfig.projectId);
const V = '10.12.2';
let fb = null;

async function boot() {
  if (fb) return fb;
  const base = `https://www.gstatic.com/firebasejs/${V}`;
  const [app, auth, fs] = await Promise.all([
    import(`${base}/firebase-app.js`),
    import(`${base}/firebase-auth.js`),
    import(`${base}/firebase-firestore.js`),
  ]);
  const a = app.initializeApp(firebaseConfig);
  fb = { app, auth, fs, authInst: auth.getAuth(a), db: fs.getFirestore(a) };
  return fb;
}

// onUser(user|null) is called on every auth change
export async function initCloud(onUser) {
  if (!cloudEnabled) return;
  try {
    const f = await boot();
    f.auth.onAuthStateChanged(f.authInst, (u) => onUser(u ? { uid: u.uid, name: u.displayName || u.email, email: u.email, photo: u.photoURL } : null));
  } catch (e) {
    console.warn('Firebase failed to load', e);
    onUser(null, e);
  }
}

export async function signIn() {
  const f = await boot();
  const provider = new f.auth.GoogleAuthProvider();
  await f.auth.signInWithPopup(f.authInst, provider);
}

export async function signOutUser() {
  const f = await boot();
  await f.auth.signOut(f.authInst);
}

function uid() {
  return fb && fb.authInst.currentUser ? fb.authInst.currentUser.uid : null;
}

export async function pushAttempt(a) {
  const id = uid();
  if (!id) return;
  const { doc, setDoc } = fb.fs;
  await setDoc(doc(fb.db, 'users', id, 'attempts', a.id), a);
}

export async function pushSettings(s) {
  const id = uid();
  if (!id) return;
  const { doc, setDoc } = fb.fs;
  await setDoc(doc(fb.db, 'users', id), { settings: s, updatedAt: Date.now() }, { merge: true });
}

export async function pullAll() {
  const id = uid();
  if (!id) return { attempts: [], settings: null };
  const { collection, getDocs, doc, getDoc } = fb.fs;
  const snap = await getDocs(collection(fb.db, 'users', id, 'attempts'));
  const attempts = [];
  snap.forEach((d) => attempts.push(d.data()));
  const u = await getDoc(doc(fb.db, 'users', id));
  return { attempts, settings: u.exists() ? u.data().settings || null : null };
}
