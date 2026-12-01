# Content Acquisition

**Status (2026-12-01): fully automatic import from an Instagram reel URL is a product
feasibility blocker.** No permitted, reliable channel gives a third-party app the video or
caption of an arbitrary public reel from its URL. The product must be designed around content
the **user supplies** at share time. This document explains why, what does work, and what must
still be verified on real devices (Milestone 4).

> This is an engineering assessment, not legal advice. Have counsel review Meta's Platform
> Terms, Developer Policies and Instagram Terms of Use before launch.

## 1. Summary table

| Input the user shares | Works automatically? | What the pipeline gets | Notes |
|---|---|---|---|
| Instagram reel URL only | **No** | Canonical URL only (for dedup / "open original") | We don't fetch or scrape it. The user is asked for content |
| URL + pasted caption | Yes (Tier 1) | Caption text | Most reliable path. Caption is copied from Instagram |
| URL + saved video file | Yes (Tier 2/3) | Transcript + on-screen text | Only works when the creator allows downloads. Has a watermark |
| Screen recording of the reel | Yes (Tier 2/3) | Transcript + on-screen text | Always possible for the user. Larger files |
| Screenshot(s) | Yes (Tier 2) | On-screen text via OCR | Good for text-card style reels and captions |
| Free-text user note | Yes (Tier 1) | Note text | e.g. "the taco place in Austin from Sam's story" |
| `fixture://<id>` | Dev only | Synthetic sample | `FixtureContentProvider`. Never enabled in production |

## 2. Why automatic URL import is not feasible (assumptions that fail)

Each assumption below would have to hold for "paste a link, get structured data" to work.
None of them currently hold.

**A1. "There is an official API that returns a reel's media or caption from its URL."**
This is false. The Instagram Basic Display API, which read a user's *own* media, was retired on
2024-12-04. The Instagram Graph API (Instagram Login or Facebook Login) only returns media
owned by the authenticated professional account. You can't look up an arbitrary reel by its
shortcode.

**A2. "Business Discovery can read other accounts' reels."**
Partly true, and not enough. Business Discovery reads public media of other **Business/Creator**
accounts, not personal accounts. It needs Facebook Login with a professional account, Advanced
Access through App Review, and it is rate-limited. You query it by **username**, not by reel URL,
so you'd have to page through an account's media to find the reel. Secondary sources report
that `media_url` is omitted for reels with licensed audio or with downloads disabled. Treat
that as unverified until tested.

**A3. "oEmbed gives us the caption/thumbnail."**
This is false. Meta's oEmbed Read feature requires App Review and returns only embed HTML. On
2025-11-03 Meta removed `thumbnail_url`, `author_name` and `author_url` from all versions.
oEmbed is licensed for *displaying* an embed. It does not grant permission to store, analyse
or redistribute the content (see §4).

**A4. "The iOS/Android share sheet hands us the video."**
This is unverified and probably false. Sharing a reel from the Instagram app to a third-party
share extension is expected to give a URL (and maybe text), not the media file. The exact
`NSItemProvider` type identifiers (iOS) and `Intent` extras (Android) must be logged on real
devices (Milestone 4). iOS 26 has reports of apps reducing share payloads to URLs and of
share-extension regressions.

**A5. "We can fetch the public reel page and parse it."**
This isn't permitted. The Instagram Terms of Use prohibit automated collection without
permission. Page structure and login walls change often, and doing this at scale needs proxies
and evasion. The spec explicitly rules out bypassing access controls and building on paid
scraping services.

**A6. "Embedding permission implies analysis permission."**
This is false; see §4.

**Consequence:** the URL is useful as an identifier (dedup, "view original", attribution), not
as a content source. The MVP flow must ask the user for content when only a URL arrives.
`InstagramLinkProvider` does exactly this and returns `needs_user_input`.

## 3. Recommended MVP acquisition flow

1. User taps **Share → little-things** in Instagram.
2. The share extension receives the URL (verify what else it gets in Milestone 4).
3. The app shows a compact sheet with:
   - **Paste caption.** One tap if the clipboard holds text. Instagram has "Copy" on captions
     via long-press. Verify this per platform.
   - **Add video.** The user can pick from the camera roll after Instagram's "Download", or use
     a screen recording.
   - **Add screenshots.**
   - **Add a note.**
4. The pipeline runs Tier 1 on the text and escalates to Tier 2/3 only if media was supplied
   and the text was insufficient.
5. Before anything is saved, the user confirms the extracted place name and city. Map links
   are flagged `requires_user_confirmation`.

What to measure in Milestone 4: the share payload per platform, how often clipboard paste
works, and how much friction each extra step adds (drop-off). If too many users abandon at the
"paste caption" step, that's a product risk to resolve before Milestone 6.

## 4. Rights and storage rules (implemented or to implement)

- Analyse only content the user supplied, for that user's own library. Don't build shared
  catalogues from other users' imports without a separate rights review.
- **Tier 0 cache:** keyed on the user-supplied inputs. Before reusing extraction results
  *across* users (e.g. two users saving the same reel), confirm that reuse is permitted.
  Cross-user reuse is off by design today: the cache is local to the pipeline instance.
- Temporary audio is deleted immediately after transcription, and per-import temp dirs are
  removed in a `finally` block. Store user-uploaded video only if the product needs it, and say
  so in the privacy policy.
- Store and show the canonical URL so users can return to the original. Embeds, if shown, must
  go through the official embed with its attribution.

## 5. Provider architecture

`src/little_things/acquisition/` defines `ContentProvider` with `can_handle()` and `acquire()`.
Only providers named in `LT_ALLOWED_PROVIDERS` can run.

| Provider | Purpose | Network access |
|---|---|---|
| `user_provided` | Caption, note, video and screenshots from the user | None |
| `instagram_link` | Canonicalises the URL and asks for content | None |
| `fixture` | Synthetic development samples | None |

**Adding a provider** (e.g. Business Discovery for creators who opt in, or a platform with a
permissive API) requires a written rights assessment in this file, a config flag that's off by
default, and tests. No provider may bypass authentication, private-content restrictions or
rate limits.

## 6. Open questions to resolve

1. Exact share-sheet payloads from the Instagram app on iOS 26+ and Android 15+ (Milestone 4).
2. Whether Business Discovery's current fields would help a creator-opt-in feature. Needs
   App Review.
3. Legal review of storing extracted facts (place names, ingredients) derived from
   user-supplied third-party content.
4. Other platforms (TikTok, YouTube Shorts) have different API terms. Assess each separately
   before adding a provider.

## Sources

- Meta, *oEmbed Updates* (2025-04-08): https://developers.facebook.com/blog/post/2025/04/08/oembed-updates/
- Meta, *Instagram Platform changelog*: https://developers.facebook.com/documentation/instagram-platform/changelog/
- Iframely, *Facebook & Instagram oEmbed thumbnail deprecation*: https://iframely.com/updates/193071-facebook-and-instagram-oembed-thumbnail-deprecation
- Business Discovery field behaviour (secondary sources, verify): https://www.tryadeli.com/blog/instagram-business-discovery-api, https://www.blotato.com/blog/instagram-api-pricing
- Apple Developer Forums on iOS 26 share-extension payload changes: https://developer.apple.com/forums/thread/839811
