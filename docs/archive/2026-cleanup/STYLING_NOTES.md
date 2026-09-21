# MSR Platform Styling Notes

## Current Styling Configuration

### ✅ What's Included

1. **Professional UI Theme**
   - Custom color palette with gradients
   - Enhanced cards, KPIs, and buttons
   - Modern typography with Inter font
   - Professional shadows and transitions
   - No Streamlit branding

2. **Sidebar**
   - Light gradient background (f8fafc → ffffff)
   - Subtle blue accent border
   - Consistent across all pages

3. **Form Elements**
   - Text inputs: Rounded corners with focus effects
   - Buttons: Gradient backgrounds with hover animations
   - Tabs: Modern rounded design
   - **Dropdowns/Selectboxes: Standard Streamlit defaults**

### 📋 Design Decisions

**Dropdown Menus:**
- Using Streamlit's default styling for maximum compatibility
- Ensures all selected values are clearly visible
- Consistent behavior across all form elements

**Sidebar:**
- Light theme for better readability
- Maintains professional appearance
- Works seamlessly with all pages

### 🎨 Color Palette

- **Primary**: #1d4ed8 (Blue)
- **Secondary**: #0891b2 (Cyan)
- **Success**: #047857 (Emerald)
- **Warning**: #b45309 (Amber)
- **Danger**: #b91c1c (Red)
- **Text**: #0f172a (Dark)

### 📁 Key Files

- `src/msr_em/ui_theme.py` - Main styling CSS
- `src/msr_em/plot_config.py` - Chart/plot configuration
- `.streamlit/config.toml` - Streamlit theme settings

### 🔄 Applying Changes

After modifying CSS:
1. Save the file
2. Refresh browser (Cmd+Shift+R or Ctrl+Shift+R)

After modifying `.streamlit/config.toml`:
1. Stop Streamlit (Ctrl+C)
2. Restart: `streamlit run app.py`

---

**Last Updated**: 2026-04-12
