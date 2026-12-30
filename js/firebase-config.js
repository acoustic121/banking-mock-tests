// Firebase web-app config for Google sign-in + cross-device sync.
// These values are NOT secret - they only identify the project. Data is protected
// by the Firestore rules in firestore.rules (each user can only read/write their own data).
// Leave apiKey empty to run without sync (history then stays in the browser only).
export const firebaseConfig = {
  apiKey: 'AIzaSyApcII_hyM0Ibm7vdu_dJ5iAxZItaLFMVI',
  authDomain: 'bankprep-78dec.firebaseapp.com',
  projectId: 'bankprep-78dec',
  storageBucket: 'bankprep-78dec.firebasestorage.app',
  messagingSenderId: '661190880562',
  appId: '1:661190880562:web:db2932d3ae6bc5e15fbb2b',
};
