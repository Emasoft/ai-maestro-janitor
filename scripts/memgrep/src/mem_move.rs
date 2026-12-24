//! `move-mem-atom` (#358 item 4): lift an atom that sits in or below a footer section to where
//! `new-mem-atom` would have put it. This is the repair `atom-after-footer` and
//! `foreign-content-in-link-section` ask for; without a verb it took a whole-page rewrite.

use crate::md;
use crate::memory::{
    Fence, atom_id_matches, atom_segment_end, fence_step, first_block_property_marker,
    locate_atom_body_matching, parse_block_props, read_page_for_write, reindex_owning_scope, rel,
    status_from_props, unclosed_fence_hint,
};
use crate::page_layout::{layout_boundary, link_sections};
use crate::write_gate;
use anyhow::Result;
use std::collections::BTreeSet;
use std::path::PathBuf;

#[derive(clap::Parser)]
#[command(
    name = "memgrep move-mem-atom",
    about = "move one atom INSIDE its page, above the link sections, `## Superseded` and the Notes; id, lessons and links are kept",
    after_help = "EXAMPLES:\n\
        \x20 # repair an `atom-after-footer` or `foreign-content-in-link-section` finding\n\
        \x20 memgrep move-mem-atom --page .claude/project/memory/hub.md --atom ATOM-234P-U35Q\n\
        \x20 # print the resulting page without writing it\n\
        \x20 memgrep move-mem-atom --page hub.md --atom ATOM-234P-U35Q --dry-run\n\
        \x20 # guard against the page having changed since you last read it\n\
        \x20 memgrep move-mem-atom --page hub.md --atom ATOM-234P-U35Q --base-sha256 $(sha256sum hub.md | cut -d' ' -f1)\n\
        \x20 # to move an atom to ANOTHER page use `memgrep migrate-mem-atom`\n"
)]
struct MoveAtomArgs {
    /// The wikimem page (`.md`) that holds the atom.
    #[arg(long = "page")]
    page: PathBuf,
    /// The atom to move: `^name`, its canonical `ATOM-XXXX-XXXX`, or the bare 8-char payload.
    #[arg(long = "atom")]
    atom: String,
    /// Compare-and-swap staleness guard: the sha256 of the page as you last read it. On mismatch
    /// nothing is written.
    #[arg(long = "base-sha256")]
    base_sha256: Option<String>,
    /// Print the resulting page without writing anything.
    #[arg(long = "dry-run")]
    dry_run: bool,
    /// Also descend into hidden files/dirs when reindexing (default off).
    #[arg(long = "hidden")]
    hidden: bool,
}

/// The page with `atom` moved above the footer, or `None` when it already stands there.
fn move_atom_compute(text: &str, atom: &str) -> Result<Option<String>> {
    let query = atom.strip_prefix('^').unwrap_or(atom);
    let (marker, _) = locate_atom_body_matching(text, &|id: &str| atom_id_matches(id, query))
        .ok_or_else(|| anyhow::anyhow!("no atom answering `{atom}` on the page{}", unclosed_fence_hint(text)))?;
    let lines: Vec<&str> = text.lines().collect();
    let Some((_, props_end, _, props)) = first_block_property_marker(lines[marker]) else {
        anyhow::bail!("`{atom}` is a `[^N]` lesson, not an atom — lessons stay in the Notes section");
    };
    if status_from_props(&parse_block_props(&props)) == "superseded" {
        anyhow::bail!("atom `{atom}` is superseded — retired atoms stay under `## Superseded`");
    }
    let Some(boundary) = layout_boundary(text).filter(|b| *b <= marker) else {
        return Ok(None);
    };
    let end = atom_segment_end(&lines, marker);
    let mut fence: Option<Fence> = None;
    if lines[marker + 1..end]
        .iter()
        .any(|l| !fence_step(l, &mut fence) && fence.is_none() && l.starts_with("[^") && l.contains("]:"))
    {
        anyhow::bail!(
            "atom `{atom}` is followed by `[^N]:` lesson definitions with no heading between — put the \
             `## Notes and lessons learned` heading above them first; nothing was written"
        );
    }

    // The links the atom leaves behind as bare bullets, and the line they go to: with the section's
    // own bullets, above its first atom, because any later line belongs to an atom's body.
    let mut bullets: Vec<String> = Vec::new();
    let mut at = marker;
    if let Some(s) = link_sections(text).iter().find(|s| s.heading < marker && marker < s.end) {
        let first = (s.heading + 1..=marker)
            .find(|&i| first_block_property_marker(lines[i]).is_some())
            .unwrap_or(marker);
        let urls = |from: usize, to: usize| -> Vec<String> {
            let part = lines[from..to].join("\n");
            md::build_context(&part, to - from).links.into_iter().map(|l| l.url.trim().to_string()).collect()
        };
        let mut seen: BTreeSet<String> =
            urls(s.heading + 1, first).iter().map(|u| u.to_ascii_lowercase()).collect();
        // The body may start on the marker line, behind the props.
        let tail = md::build_context(&lines[marker][props_end..], 1).links;
        let own = tail.into_iter().map(|l| l.url.trim().to_string()).chain(urls(marker + 1, end));
        for url in own {
            let low = url.to_ascii_lowercase();
            // Page names only: a path, an external URL, an anchor or an atom id is no section edge.
            if !url.contains(['/', ':', '#']) && !low.ends_with(".md") && !low.starts_with("atom-") && seen.insert(low) {
                bullets.push(format!("- [[{url}]]"));
            }
        }
        at = first;
        while at > s.heading + 1 && lines[at - 1].trim().is_empty() {
            at -= 1;
        }
    }

    // `boundary <= section heading < at <= marker < end`, so four slices hold the whole page.
    let mut out: Vec<&str> = lines[..boundary].to_vec();
    if out.last().is_some_and(|l| !l.trim().is_empty()) {
        out.push("");
    }
    out.extend(&lines[marker..end]);
    out.push("");
    if bullets.is_empty() {
        out.extend(&lines[boundary..marker]);
    } else {
        out.extend(&lines[boundary..at]);
        if !out.last().is_some_and(|l| l.starts_with("- ")) {
            out.push("");
        }
        out.extend(bullets.iter().map(String::as_str));
        if at == marker || !lines[at].trim().is_empty() {
            out.push("");
        }
        out.extend(&lines[at..marker]);
    }
    // One blank line, not two, where the atom stood.
    let blank_before = out.last().is_some_and(|l| l.trim().is_empty());
    out.extend(lines[end..].iter().skip_while(|l| blank_before && l.trim().is_empty()));
    let mut new = out.join("\n").trim_end().to_string();
    new.push('\n');
    Ok(Some(new))
}

/// `memgrep move-mem-atom --page P --atom ID [--dry-run] [--base-sha256 H]`. One page, one gated
/// atomic write; the gate's id rule proves that no atom or lesson was lost or changed. The page
/// `lmd:` stays: a move changes no fact (WM-NOTE-04).
pub fn cmd_move_atom_cli(args: &[String]) -> Result<()> {
    use clap::Parser as _;
    let a = MoveAtomArgs::parse_from(
        std::iter::once("memgrep move-mem-atom".to_string()).chain(args.iter().cloned()),
    );
    let _guard = write_gate::acquire(&write_gate::scope_root_for(&a.page))?;
    if let Some(base) = a.base_sha256.as_deref() {
        write_gate::check_base(&a.page, base)?;
    }
    let text = read_page_for_write(&a.page)?;
    let Some(new) = move_atom_compute(&text, &a.atom)? else {
        println!("{}\t{} is already above the footer sections", rel(&a.page), a.atom);
        return Ok(());
    };
    if a.dry_run {
        println!("[dry-run] would move {} above the footer sections of {}\n{new}", a.atom, rel(&a.page));
        return Ok(());
    }
    crate::pre_write::write_gated(&a.page, &new)?;
    reindex_owning_scope(&a.page, a.hidden)?;
    println!("{}\tmoved {} above the footer sections", rel(&a.page), a.atom);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::move_atom_compute;

    /// A body that starts on the marker line gives its link too; a page with no link section gets
    /// no bullet; lesson definitions right under the atom are not carried along.
    #[test]
    fn move_atom_compute_covers_the_marker_line_the_notes_and_loose_lessons() {
        let got = move_atom_compute(
            "live\n\n## See also\n\n^ATOM-MOVE-0001 [keywords: k] see [[Leaf|x]] and [[ATOM-LIVE-0001]]\n",
            "ATOM-MOVE-0001",
        );
        assert_eq!(
            got.unwrap().unwrap(),
            "live\n\n^ATOM-MOVE-0001 [keywords: k] see [[Leaf|x]] and [[ATOM-LIVE-0001]]\n\n## See also\n\n- [[Leaf]]\n"
        );
        let notes = "live\n\n## Notes and lessons learned\n\n^ATOM-MOVE-0001 [keywords: k]\nsee [[leaf]]\n";
        assert_eq!(
            move_atom_compute(notes, "^ATOM-MOVE-0001").unwrap().unwrap(),
            "live\n\n^ATOM-MOVE-0001 [keywords: k]\nsee [[leaf]]\n\n## Notes and lessons learned\n"
        );
        let err = move_atom_compute(&format!("{notes}\n[^1]: [id: ATOM-LESS-0001] x\n"), "ATOM-MOVE-0001");
        assert!(err.unwrap_err().to_string().contains("lesson definitions"));
    }
}
