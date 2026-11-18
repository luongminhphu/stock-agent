// _plain.js — test helper: view output with glossary term buttons unwrapped to their text,
// so assertions about copy do not depend on which words are glossary terms.
export const plain = (out) => String(out).replace(/<button type="button" class="term"[^>]*>([\s\S]*?)<\/button>/g, '$1');
