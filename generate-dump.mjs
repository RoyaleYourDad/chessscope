import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Configuration
const TARGET_DIR = process.argv[2] || '.'; // Directory to scan
const OUTPUT_FILE = 'source-dump.txt';     // Output filename
const SKIP_DIRS = new Set(['.git', 'node_modules', 'dist', 'build', 'data']);

const root = path.resolve(TARGET_DIR);
const outFile = path.join(root, OUTPUT_FILE);

function include(filename) {
  // Skip binary files or specific extensions if needed
  const ext = path.extname(filename).toLowerCase();
  const skipExts = ['.png', '.jpg', '.ico', '.woff', '.woff2', '.ttf', '.lock'];
  if (skipExts.includes(ext)) return false;
  return true;
}

const rels = [];

function walk(dir, prefix = '') {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  for (const entry of entries) {
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) continue;
      walk(path.join(dir, entry.name), rel);
    } else if (entry.isFile() && include(entry.name)) {
      rels.push(rel);
    }
  }
}

walk(root);
rels.sort((a, b) => a.localeCompare(b));

// Build File Tree String
function buildTree(paths) {
  const tree = { dirs: new Map(), files: [] };
  for (const rel of paths) {
    const parts = rel.split('/');
    let node = tree;
    for (let i = 0; i < parts.length - 1; i += 1) {
      if (!node.dirs.has(parts[i])) node.dirs.set(parts[i], { dirs: new Map(), files: [] });
      node = node.dirs.get(parts[i]);
    }
    node.files.push(parts[parts.length - 1]);
  }
  
  const lines = [];
  function render(node, prefix, isLast) {
    const dirs = Array.from(node.dirs.keys()).sort();
    const files = node.files.slice().sort();
    const entries = [...dirs.map(n => ({ name: n, dir: true })), ...files.map(n => ({ name: n, dir: false }))];
    
    entries.forEach((entry, idx) => {
      const last = idx === entries.length - 1;
      const connector = last ? '`-- ' : '|-- ';
      lines.push(`${prefix}${connector}${entry.name}${entry.dir ? '/' : ''}`);
      if (entry.dir) {
        render(node.dirs.get(entry.name), prefix + (last ? '    ' : '|   '), last);
      }
    });
  }
  render(tree, '', true);
  return lines.join('\n');
}

// Generate Content
const chunks = [];
chunks.push(`${path.basename(root)} source dump`);
chunks.push(`files: ${rels.length}`);
chunks.push('');
chunks.push('FILE TREE');
chunks.push(buildTree(rels));
chunks.push('');

let totalBytes = 0;
for (const rel of rels) {
  const full = path.join(root, rel);
  try {
    const content = fs.readFileSync(full, 'utf8').replace(/\r/g, '');
    totalBytes += content.length;
    chunks.push('='.repeat(79));
    chunks.push(`FILE: ${rel}`);
    chunks.push('='.repeat(79));
    // Ensure file ends with newline in dump if it had one, otherwise just content
    chunks.push(content.endsWith('\n') ? content.slice(0, -1) : content);
    chunks.push('');
  } catch (err) {
    console.warn(`Could not read ${rel}: ${err.message}`);
  }
}

fs.writeFileSync(outFile, chunks.join('\n'), 'utf8');
console.log(`Wrote ${outFile}`);
console.log(`${rels.length} files, ${totalBytes} chars of source.`);