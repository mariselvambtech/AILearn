"""
Helper functions for fallback extraction strategies.

This module provides heuristics and fuzzy matching logic (e.g., Levenshtein distance) 
to locate elements when strict Playwright selectors fail. It's a critical part of the 
"self-healing" mechanism allowing the Playwright Client to gracefully handle minor 
UI changes without immediately throwing an error back to the AI Brain.
"""

from typing import List, Dict, Optional, Any

# Locator priority: prefer stable selectors (unified 13 strategies matching server)
LOCATOR_PRIORITY = {
    "test-id": 0,
    "id": 1,
    "name": 2,
    "href": 3,
    "placeholder": 4,
    "alt": 5,
    "aria-label": 6,
    "title": 7,
    "label": 8,
    "css": 9,
    "role": 10,
    "text": 11,
    "xpath": 12
}


def _get_active_page(page):
    """
    Returns the active Playwright page/tab from context if multiple tabs exist.
    """
    try:
        if page and hasattr(page, "context") and page.context and hasattr(page.context, "pages") and isinstance(page.context.pages, (list, tuple)) and len(page.context.pages) > 0:
            return page.context.pages[-1]
    except Exception:
        pass
    return page


async def _create_locator_obj(target_page, loc: Dict):
    """Create locator object supporting all 13 locator strategy types across main page and frames."""
    loc_type = loc.get("type")
    loc_value = loc.get("value", "")

    if loc_type == "test-id":
        return target_page.get_by_test_id(loc_value)
    elif loc_type == "id":
        return target_page.locator(f"#{loc_value}")
    elif loc_type == "name":
        return target_page.locator(f"[name='{loc_value}']")
    elif loc_type == "href":
        return target_page.locator(f"[href='{loc_value}']")
    elif loc_type == "placeholder":
        return target_page.get_by_placeholder(loc_value)
    elif loc_type == "alt":
        return target_page.get_by_alt_text(loc_value, exact=True).or_(target_page.locator(f"[alt='{loc_value}']"))
    elif loc_type == "aria-label":
        return target_page.get_by_label(loc_value, exact=True).or_(target_page.locator(f"[aria-label='{loc_value}']"))
    elif loc_type == "title":
        return target_page.get_by_title(loc_value, exact=True).or_(target_page.locator(f"[title='{loc_value}']"))
    elif loc_type == "label":
        return target_page.get_by_label(loc_value).or_(target_page.locator(f"label:has-text('{loc_value}')"))
    elif loc_type == "css":
        return target_page.locator(loc_value)
    elif loc_type == "role":
        role_name = loc.get("name")
        return target_page.get_by_role(loc_value, name=role_name) if role_name else target_page.get_by_role(loc_value)
    elif loc_type == "text":
        return target_page.get_by_text(loc_value)
    elif loc_type == "xpath":
        return target_page.locator(f"xpath={loc_value}")
    return None


async def drag_and_drop_with_fallback(
    page,
    source_locators: List[Dict],
    target_locators: List[Dict],
    source_coords: Optional[Dict[str, int]] = None,
    target_coords: Optional[Dict[str, int]] = None
) -> bool:
    """
    Drag and drop with 13-rank locator resolution fallback and mouse coordinate fallback.
    """
    target_page = _get_active_page(page)

    sorted_src = sorted(source_locators or [], key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
    sorted_tgt = sorted(target_locators or [], key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))

    # Pass 1: Try locator-based drag_to
    for s_loc in sorted_src:
        try:
            src_obj = await _create_locator_obj(target_page, s_loc)
            if not src_obj:
                continue
            for t_loc in sorted_tgt:
                try:
                    tgt_obj = await _create_locator_obj(target_page, t_loc)
                    if not tgt_obj:
                        continue
                    await src_obj.drag_to(tgt_obj, timeout=4000)
                    return True
                except Exception:
                    continue
        except Exception:
            continue

    # Pass 2: Coordinate mouse fallback
    if source_coords and target_coords and hasattr(target_page, "mouse"):
        try:
            sx, sy = source_coords.get("x", 0), source_coords.get("y", 0)
            tx, ty = target_coords.get("x", 0), target_coords.get("y", 0)
            await target_page.mouse.move(sx, sy)
            await target_page.mouse.down()
            await target_page.mouse.move(tx, ty, steps=10)
            await target_page.mouse.up()
            return True
        except Exception as e:
            print(f" [drag_and_drop_with_fallback] Coordinate drag error: {e}")

    return False


async def click_with_fallback(page, locators: List[Dict], expected_context: Optional[str] = None) -> bool:
    """
    Try multiple locators in priority order until one successfully clicks.
    Fortified against all 7 failure scenarios (Dynamic IDs, Obscured overlays,
    iFrames, Lazy-loading, Hydration delays, Custom dropdowns, Multi-tab focus)
    and validates Pre-Click Semantic Verification against expected_context (Decision 14).
    """
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    target_page = _get_active_page(page)
    
    # Scenario 5: Ensure page DOM hydration state is ready
    try:
        await target_page.wait_for_load_state("domcontentloaded", timeout=2000)
    except Exception:
        pass

    sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
    errors = []
    semantic_errors = []
    print(f"[SEARCH] Attempting click with {len(sorted_locators)} locators" + (f" (expected: '{expected_context}')" if expected_context else "") + "...")

    # Helper function to attempt locator click across main page and iFrames (Scenario 3)
    async def _try_click_locator(loc_obj, loc_type, force=False):
        # Scenario 2 & 4: Auto scroll into view before click
        try:
            if await loc_obj.count() > 0:
                await loc_obj.first.scroll_into_view_if_needed(timeout=1500)
        except Exception:
            pass

        # Decision 14: Pre-Click Semantic Verification
        if expected_context:
            from .skill_executor import extract_rich_snapshot, verify_semantic_context, SemanticVerificationError
            snapshot = await extract_rich_snapshot(loc_obj)
            verify_semantic_context(snapshot, expected_context)

        try:
            await loc_obj.click(force=force, timeout=4000)
            return True
        except Exception as click_err:
            if "strict mode" in str(click_err).lower():
                print(f"  [WARN] Strict mode resolution ({loc_type}); targeting first matching visible element...")
                count = await loc_obj.count()
                for idx in range(min(count, 10)):
                    elem = loc_obj.nth(idx)
                    try:
                        if await elem.is_visible():
                            if expected_context:
                                from .skill_executor import extract_rich_snapshot, verify_semantic_context
                                snap = await extract_rich_snapshot(elem)
                                verify_semantic_context(snap, expected_context)
                            await elem.click(force=force, timeout=3000)
                            return True
                    except Exception:
                        continue
                await loc_obj.first.click(force=True, timeout=3000)
                return True
            raise click_err

    # Pass 1: Standard & iFrame resolution
    for i, loc in enumerate(sorted_locators):
        loc_type = loc.get("type")
        loc_value = loc.get("value", "")
        
        try:
            print(f"  Attempt {i+1}/{len(sorted_locators)}: {loc_type}='{loc_value[:50]}'")
            loc_obj = await _create_locator_obj(target_page, loc)
            if not loc_obj:
                errors.append(f"{loc_type}: Unknown locator type")
                continue

            if await _try_click_locator(loc_obj, loc_type, force=False):
                print(f"  [OK] Click successful with {loc_type}")
                return True

        except Exception as e:
            from .skill_executor import SemanticVerificationError
            if isinstance(e, SemanticVerificationError):
                print(f"  [WARN] Semantic verification mismatch on {loc_type}: {e}")
                semantic_errors.append(e)
                errors.append(f"{loc_type}: Semantic verification failed ({e})")
                continue

            # Scenario 3: Check inside target_page.frames if main frame failed
            iframe_success = False
            if hasattr(target_page, "frames"):
                for frame in target_page.frames:
                    if frame == target_page.main_frame:
                        continue
                    try:
                        frame_loc = await _create_locator_obj(frame, loc)
                        if frame_loc and await _try_click_locator(frame_loc, f"{loc_type}-iframe", force=False):
                            print(f"  [OK] Click successful inside iframe with {loc_type}")
                            iframe_success = True
                            break
                    except Exception as frame_e:
                        if isinstance(frame_e, SemanticVerificationError):
                            semantic_errors.append(frame_e)
                        continue
            if iframe_success:
                return True

            error_msg = str(e)[:100]
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")

    # Pass 2 (Resilience Pass): Scenario 4 (Lazy-loading auto-scroll) + Scenario 2 (Force overlay bypass)
    print("  [RETRY] Triggering lazy-load auto-scroll & overlay bypass pass...")
    try:
        await target_page.mouse.wheel(0, 400)
        await target_page.wait_for_timeout(500)
    except Exception:
        pass

    for loc in sorted_locators:
        loc_type = loc.get("type")
        try:
            loc_obj = await _create_locator_obj(target_page, loc)
            if loc_obj and await _try_click_locator(loc_obj, loc_type, force=True):
                print(f"  [OK] Click successful on retry (force/scroll) with {loc_type}")
                return True
        except Exception as e:
            from .skill_executor import SemanticVerificationError
            if isinstance(e, SemanticVerificationError):
                semantic_errors.append(e)
            continue

    # If all locators failed and semantic verification errors occurred, raise SemanticVerificationError
    if semantic_errors:
        raise semantic_errors[0]

    # All locators failed
    error_report = f"[ERROR] All {len(sorted_locators)} locators failed for click:\n"
    for err in errors:
        error_report += f"  - {err}\n"
    raise Exception(error_report)


async def type_with_fallback(
    page: Any,
    locators: List[Dict[str, Any]],
    text: str,
    timeout_ms: int = 5000,
) -> bool:
    """
    Try multiple locators in priority order to type text.
    
    Args:
        page: Playwright page
        locators: List of locator dicts
        text: Text to type
        timeout_ms: Timeout in milliseconds applied to each clear() and fill() attempt
    
    Returns:
        True if any locator succeeded
        
    Raises:
        Exception if all locators failed
    """
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    target_page = _get_active_page(page)
    sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
    
    errors = []
    print(f"[SEARCH] Attempting type with {len(sorted_locators)} locators...")
    
    for i, loc in enumerate(sorted_locators):
        loc_type = loc.get("type")
        loc_value = loc.get("value", "")
        
        try:
            print(f"  Attempt {i+1}/{len(sorted_locators)}: {loc_type}='{loc_value[:50]}'")
            
            # Create locator (reuse _create_locator_obj for all 13 strategies)
            loc_obj = await _create_locator_obj(target_page, loc)
            if not loc_obj:
                errors.append(f"{loc_type}: Unknown locator type")
                continue
            
            # Try typing; handle strict mode violation if multiple elements match
            try:
                await loc_obj.clear(timeout=timeout_ms)
                await loc_obj.fill(text, timeout=timeout_ms)
            except Exception as type_err:
                if "strict mode" in str(type_err).lower():
                    print(f"  [WARN] Strict mode resolution ({loc_type}); targeting first matching visible element...")
                    count = await loc_obj.count()
                    typed = False
                    for idx in range(min(count, 10)):
                        elem = loc_obj.nth(idx)
                        try:
                            if await elem.is_visible():
                                await elem.clear(timeout=timeout_ms)
                                await elem.fill(text, timeout=timeout_ms)
                                typed = True
                                break
                        except Exception:
                            continue
                    if not typed:
                        await loc_obj.first.clear(timeout=timeout_ms)
                        await loc_obj.first.fill(text, timeout=timeout_ms)
                else:
                    raise type_err

            print(f"  [OK] Type successful with {loc_type}")
            return True
            
        except PlaywrightTimeoutError:
            error_msg = f"Element not found/typeable (timeout)"
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")
        except Exception as e:
            error_msg = str(e)[:100]
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")
    
    # All locators failed
    error_report = f"[ERROR] All {len(sorted_locators)} locators failed for type:\\n"
    for err in errors:
        error_report += f"  - {err}\\n"
    raise Exception(error_report)


async def select_with_fallback(page, locators: List[Dict], value: str) -> bool:
    """
    Try multiple locators in priority order to select a dropdown value.
    
    Args:
        page: Playwright page
        locators: List of locator dicts
        value: Value to select
    
    Returns:
        True if any locator succeeded
        
    Raises:
        Exception if all locators failed
    """
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
    
    errors = []
    print(f"[SEARCH] Attempting select with {len(sorted_locators)} locators...")
    
    for i, loc in enumerate(sorted_locators):
        loc_type = loc.get("type")
        loc_value = loc.get("value", "")
        
        try:
            print(f"  Attempt {i+1}/{len(sorted_locators)}: {loc_type}='{loc_value[:50]}'")
            
            # Create locator
            if loc_type == "id":
                loc_obj = page.locator(f"#{loc_value}")
            elif loc_type == "name":
                loc_obj = page.locator(f"[name='{loc_value}']")
            elif loc_type == "css":
                loc_obj = page.locator(loc_value)
            elif loc_type == "xpath":
                loc_obj = page.locator(f"xpath={loc_value}")
            else:
                errors.append(f"{loc_type}: Unsupported locator for select")
                continue
            
            # Try selecting
            try:
                await loc_obj.select_option(value, timeout=3000)
                print(f"  [OK] Select successful with {loc_type}")
                return True
            except Exception as sel_err:
                if "not a <select>" in str(sel_err).lower() or "not a select" in str(sel_err).lower():
                    print(f"  [WARN] Target is custom listbox dropdown (not a <select>). Triggering click fallback...")
                    await loc_obj.click(timeout=3000)
                    opt_loc = page.get_by_text(value, exact=False).or_(page.locator(f"[role='option']:has-text('{value}'), li:has-text('{value}'), .custom-option:has-text('{value}')"))
                    await opt_loc.first.click(timeout=3000)
                    print(f"  [OK] Custom dropdown select successful with {loc_type}")
                    return True
                else:
                    raise sel_err
            
        except PlaywrightTimeoutError:
            error_msg = f"Element not found (timeout)"
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")
        except Exception as e:
            error_msg = str(e)[:100]
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")
    
    # All locators failed
    error_report = f"[ERROR] All {len(sorted_locators)} locators failed for select:\\n"
    for err in errors:
        error_report += f"  - {err}\\n"
    raise Exception(error_report)


async def extract_with_fallback(page, locators: List[Dict], extract_type: str, 
                                attribute_name: str = None) -> str:
    """
    Extract data using fallback locator strategy.
    
    Args:
        page: Playwright page
        locators: List of locators to try
        extract_type: 'text' or 'attribute'
        attribute_name: Attribute to extract (if extract_type='attribute')
    
    Returns:
        Extracted value as string
        
    Raises:
        Exception if all locators failed
    """
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
    
    errors = []
    print(f"[SEARCH] Extracting using {len(sorted_locators)} locators...")
    
    for i, loc in enumerate(sorted_locators):
        loc_type = loc.get("type")
        loc_value = loc.get("value", "")
        
        try:
            print(f"  Attempt {i+1}/{len(sorted_locators)}: {loc_type}='{loc_value[:50]}'")
            
            # Create locator (reuse _create_locator_obj for all 13 strategies)
            loc_obj = await _create_locator_obj(page, loc)
            if not loc_obj:
                errors.append(f"{loc_type}: Unknown locator type")
                continue
            
            # Extract data
            if extract_type == "text":
                value = await loc_obj.inner_text(timeout=5000)
            else:  # attribute
                value = await loc_obj.get_attribute(attribute_name, timeout=5000)
                if value is None:
                    value = ""
            
            print(f"  [OK] Extraction successful: '{value[:100]}'")
            return value
            
        except PlaywrightTimeoutError:
            error_msg = f"Element not found (timeout)"
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")
        except Exception as e:
            error_msg = str(e)[:100]
            errors.append(f"{loc_type}: {error_msg}")
            print(f"  [ERROR] {error_msg}")
    
    # All locators failed
    error_report = f"[ERROR] All {len(sorted_locators)} locators failed for extraction:\\n"
    for err in errors:
        error_report += f"  - {err}\\n"
    raise Exception(error_report)


async def extract_table_data(target_or_page, table_selector: Any = "table", column_indices: Optional[List[int]] = None, 
                             columns: Optional[List[str]] = None, max_pages: int = 1, 
                             wait_per_page: float = 2.0, page_timeout: float = 10.0,
                             retry_attempts: int = 3, **kwargs) -> Dict:
    """
    Extract table data with pagination support and robust change detection.
    
    Args:
        target_or_page: Playwright Page or Locator object
        table_selector: CSS selector for the table, or Locator if target_or_page is page
        column_indices: List of column indices to extract
        columns: List of column names corresponding to indices
        max_pages: Maximum number of pages to extract (pagination)
        wait_per_page: Seconds to wait after page change for stability (default: 2.0)
        page_timeout: Max seconds to wait for table to change (default: 10.0)
        retry_attempts: Number of retry attempts if duplicate data detected (default: 3)
    
    Returns:
        Dict with success, data (list of row dicts), and row_count
    """
    column_indices = column_indices or []
    columns = columns or []

    # Determine if target_or_page is a Locator or Page
    try:
        from playwright.async_api import Locator, Page
        is_page = isinstance(target_or_page, Page)
        is_loc = isinstance(target_or_page, Locator)
    except ImportError:
        is_page = False
        is_loc = False

    if is_loc or (hasattr(target_or_page, "first") and not hasattr(target_or_page, "goto") and not is_page):
        locator = target_or_page
        print(f"[DATA] Extracting table from Locator: {locator}")
    elif hasattr(table_selector, "first") and (not hasattr(table_selector, "goto")):
        locator = table_selector
        print(f"[DATA] Extracting table from table_selector Locator: {locator}")
    elif hasattr(target_or_page, "locator"):
        # target_or_page is page, table_selector is string or locator
        selector_str = str(table_selector or "table")
        print(f"[DATA] Extracting table: {selector_str}")
        locator = target_or_page.locator(selector_str)
    else:
        locator = target_or_page

    print(f"   Columns: {columns}")
    print(f"   Max pages: {max_pages}, Wait: {wait_per_page}s, Timeout: {page_timeout}s, Retries: {retry_attempts}")
    
    try:
        # JavaScript evaluated directly on the resolved table DOM element via Playwright Locator
        result = await locator.first.evaluate("""
            async (table, config) => {
                const { columnIndices, columns, maxPages, 
                        waitPerPage, pageTimeout, retryAttempts } = config;
                
                if (!table) {
                    console.error('[ERROR] Table element not found');
                    return { success: false, data: [], row_count: 0, error: 'Table not found' };
                }

                // Helper: Extract rows from current table state
                function extractPageRows(tableNode, indices, colNames) {
                    let activeIndices = indices || [];
                    let activeColNames = colNames || [];
                    
                    // Auto-detect columns and indices if not provided
                    if (!activeColNames.length || !activeIndices.length) {
                        const headerCells = Array.from(tableNode.querySelectorAll('thead th, thead td, tr:first-child th, tr:first-child td'));
                        if (headerCells.length > 0) {
                            activeColNames = headerCells.map((th, i) => th.innerText.trim() || `Column_${i+1}`);
                            activeIndices = activeColNames.map((_, i) => i);
                        }
                    }

                    let rows = Array.from(tableNode.querySelectorAll('tbody tr'));
                    if (!rows.length) {
                        const allTrs = Array.from(tableNode.querySelectorAll('tr'));
                        rows = allTrs.length > 1 ? allTrs.slice(1) : allTrs;
                    }

                    return rows.map(row => {
                        const cells = Array.from(row.querySelectorAll('td, th'));
                        const rowData = {};
                        if (!activeIndices.length) {
                            cells.forEach((cell, idx) => {
                                rowData[`Column_${idx+1}`] = cell.innerText.trim();
                            });
                        } else {
                            activeIndices.forEach((idx, i) => {
                                if (idx < cells.length) {
                                    const colName = activeColNames[i] || `Column_${i+1}`;
                                    rowData[colName] = cells[idx].innerText.trim();
                                }
                            });
                        }
                        return rowData;
                    }).filter(row => Object.keys(row).length > 0);
                }
                
                // Helper: Create hash from rows to detect changes
                function hashRows(rows) {
                    if (rows.length === 0) return '';
                    const first = JSON.stringify(rows[0]);
                    const last = JSON.stringify(rows[rows.length - 1]);
                    return first + '|' + last + '|' + rows.length;
                }
                
                // Helper: Find Next button
                function findNextButton() {
                    const buttons = document.querySelectorAll('button, a');
                    for (const btn of buttons) {
                        const text = btn.innerText.toLowerCase();
                        if (text.includes('next') || text === '>' || 
                            btn.getAttribute('aria-label')?.toLowerCase().includes('next')) {
                            return btn;
                        }
                    }
                    return null;
                }
                
                console.log('[DATA] Table found:', table);
                
                let allData = [];
                let currentPage = 1;
                const extractedHashes = new Set();
                
                while (currentPage <= maxPages) {
                    console.log(`[PAGE] Page ${currentPage}/${maxPages}...`);
                    
                    // STEP 1: Extract current page data
                    let pageData = extractPageRows(table, columnIndices, columns);
                    let pageHash = hashRows(pageData);
                    
                    console.log(`  Extracted ${pageData.length} rows, hash: ${pageHash.substring(0, 30)}...`);
                    
                    // STEP 2: Retry if duplicate detected
                    let retryCount = 0;
                    while (extractedHashes.has(pageHash) && retryCount < retryAttempts) {
                        console.log(`  [WARN] Duplicate data detected, retry ${retryCount + 1}/${retryAttempts}...`);
                        await new Promise(resolve => setTimeout(resolve, waitPerPage * 1000));
                        pageData = extractPageRows(table, columnIndices, columns);
                        pageHash = hashRows(pageData);
                        retryCount++;
                    }
                    
                    if (extractedHashes.has(pageHash)) {
                        console.log(`  [ERROR] Still duplicate after ${retryAttempts} retries, stopping pagination`);
                        break;
                    }
                    
                    // STEP 3: Store unique data
                    extractedHashes.add(pageHash);
                    allData.push(...pageData);
                    console.log(`  [OK] Added ${pageData.length} unique rows (total: ${allData.length})`);
                    
                    if (currentPage >= maxPages) break;
                    
                    // STEP 4: Find Next button
                    const nextBtn = findNextButton();
                    if (!nextBtn || nextBtn.disabled) {
                        console.log('  [INFO] No more pages (Next button not found or disabled)');
                        break;
                    }
                    
                    // STEP 5: Store reference for change detection
                    const oldHash = pageHash;
                    
                    // STEP 6: Click Next
                    console.log('  [NAV] Navigating to next page...');
                    nextBtn.click();
                    
                    // STEP 7: Wait for table to change (with timeout)
                    const startTime = Date.now();
                    let changed = false;
                    
                    while ((Date.now() - startTime) < (pageTimeout * 1000)) {
                        await new Promise(resolve => setTimeout(resolve, 100));
                        
                        const currentData = extractPageRows(table, columnIndices, columns);
                        const currentHash = hashRows(currentData);
                        
                        if (currentHash !== oldHash) {
                            const elapsedMs = Date.now() - startTime;
                            console.log(`  [OK] Table updated after ${elapsedMs}ms`);
                            changed = true;
                            break;
                        }
                    }
                    
                    if (!changed) {
                        console.log(`  [WARN] Timeout: Table didn't change after ${pageTimeout}s, stopping pagination`);
                        break;
                    }
                    
                    // STEP 8: Additional wait for stability
                    await new Promise(resolve => setTimeout(resolve, waitPerPage * 1000));
                    currentPage++;
                }
                
                console.log(`[OK] Extraction complete: ${allData.length} total rows from ${currentPage} pages`);
                return { success: true, data: allData, row_count: allData.length };
            }
        """, {
            "columnIndices": column_indices,
            "columns": columns,
            "maxPages": max_pages,
            "waitPerPage": wait_per_page,
            "pageTimeout": page_timeout,
            "retryAttempts": retry_attempts
        })
        
        print(f"[OK] Table extraction complete: {result.get('row_count', 0)} rows")
        return result
        
    except Exception as e:
        print(f"[ERROR] Table extraction failed: {e}")
        return {"success": False, "data": [], "row_count": 0, "error": str(e)}


async def validate_page(page, expected_url: str, timeout_ms: int = 10000):
    """
    Validate that the page URL contains the expected URL substring.
    
    Args:
        page: Playwright page
        expected_url: Expected URL substring
        timeout_ms: Timeout in milliseconds
    
    Returns:
        True if valid, raises exception if not
    """
    import asyncio
    
    start_time = asyncio.get_event_loop().time()
    timeout_seconds = timeout_ms / 1000
    
    while True:
        current_url = page.url
        if expected_url in current_url:
            print(f"[OK] Page URL validated: {current_url}")
            return True
        
        elapsed = asyncio.get_event_loop().time() - start_time
        if elapsed >= timeout_seconds:
            raise Exception(f"Page validation failed: expected '{expected_url}' in URL, got '{current_url}'")
        
        await asyncio.sleep(0.1)
