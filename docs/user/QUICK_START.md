# Quick Start Guide - Enhanced MSR Platform

## 🚀 Running Your Enhanced App

```bash
# Navigate to your project directory
cd /Users/tanome/projects/msr_em_platform

# Run the Streamlit app
streamlit run app.py
```

The app will open in your default browser at `http://localhost:8501`

---

## ✨ What to Look For

### 1. **Home Page (app.py)**
- ✅ Clean interface with no Streamlit branding
- ✅ Professional gradient hero section with top accent bar
- ✅ Enhanced cards with hover animations (try hovering!)
- ✅ Icon-based feature grid
- ✅ Improved typography with Inter font
- ✅ Gradient call-to-action box

### 2. **Sidebar**
- ✅ Dark gradient theme (#0f172a → #1e293b)
- ✅ Better contrast and readability
- ✅ Professional appearance

### 3. **Interactive Elements**
- ✅ Buttons with gradient backgrounds and lift animations
- ✅ Input fields with focus glow effects
- ✅ Rounded tabs with smooth transitions
- ✅ Custom scrollbar (scroll down to see)

### 4. **Program Dashboard (Page 6)**
- ✅ Status badge showing validation state
- ✅ Enhanced KPI cards with gradient values
- ✅ Improved visualizations

### 5. **Charts & Plots**
- ✅ Smoother curves with spline interpolation
- ✅ Larger, more visible markers
- ✅ Better hover tooltips
- ✅ Professional styling

---

## 🎨 Try These Interactions

1. **Hover over cards** - See the left accent bar animate and cards lift
2. **Hover over KPI metrics** - Watch the scale animation and radial glow
3. **Focus on input fields** - Notice the blue glow effect
4. **Click tabs** - Observe smooth transitions
5. **Scroll the page** - Check out the custom scrollbar
6. **Download charts** - Export in high resolution (3x scale)

---

## 🔧 Using New Components

### In Your Page Files

Add these imports to any page:
```python
from msr_em.ui_theme import (
    inject_pro_theme,
    render_top_banner,
    render_status_badge,
    render_feature_grid,
    render_progress_tracker,
    render_metric_comparison,
)
```

Always call at the start of your page:
```python
inject_pro_theme()
```

### Example: Add a Status Badge
```python
render_status_badge("success", "Analysis Complete")
# or
render_status_badge("warning", "Pending Review")
# or
render_status_badge("error", "Validation Failed")
```

### Example: Add a Progress Tracker
```python
steps = [
    {"label": "Scope"},
    {"label": "Design"},
    {"label": "Analysis"},
    {"label": "Results"}
]
render_progress_tracker(steps, current_step=2)  # Currently on Analysis
```

### Example: Add Feature Icons
```python
features = [
    {"icon": "⚛️", "title": "Neutronics", "detail": "OpenMC integration"},
    {"icon": "🌡️", "title": "Thermal", "detail": "CFD analysis"},
    {"icon": "📊", "title": "Analytics", "detail": "Real-time plots"}
]
render_feature_grid(features)
```

### Example: Metric Comparison with Trends
```python
metrics = [
    {
        "label": "Power Output",
        "value": "250",
        "previous": "200",  # Optional: shows % change
        "unit": "MW"
    },
    {
        "label": "Efficiency",
        "value": "44.5",
        "previous": "43.2",
        "unit": "%"
    }
]
render_metric_comparison(metrics)
```

---

## 📁 Modified Files

### Core Files
- ✅ `src/msr_em/ui_theme.py` - Enhanced CSS + new components
- ✅ `src/msr_em/plot_config.py` - Better chart styling
- ✅ `app.py` - Updated home page
- ✅ `pages/5_Program_Dashboard.py` - Example enhancements

### New Files
- ✅ `.streamlit/config.toml` - Custom theme configuration
- ✅ `UI_IMPROVEMENTS.md` - Detailed documentation
- ✅ `QUICK_START.md` - This guide!

---

## 🎯 Key Features to Test

### Animations & Transitions
1. Card hover effects (lift + shadow)
2. KPI hover effects (scale + glow)
3. Button press states
4. Tab transitions
5. Input field focus states

### Typography
- Headlines with tight letter spacing
- Gradient text on KPI values
- Professional font hierarchy
- Better line heights for readability

### Color System
- Primary gradient (blue → cyan)
- Success (green), Warning (amber), Danger (red)
- Consistent shadow system
- Professional slate/gray neutrals

---

## 🐛 Troubleshooting

### If styles don't appear:
1. Hard refresh your browser (Cmd+Shift+R on Mac, Ctrl+Shift+R on Windows)
2. Clear browser cache
3. Restart the Streamlit server
4. Check that `inject_pro_theme()` is called in your pages

### If fonts look different:
- Inter font loads from Google Fonts
- Ensure internet connection for font loading
- Fallback fonts are included (system defaults)

### If config doesn't apply:
- Make sure `.streamlit/config.toml` exists
- Restart Streamlit server after config changes
- Check file permissions

---

## 📊 Performance Notes

- Custom CSS is injected once per page load
- Google Fonts cached by browser
- No performance impact on app logic
- Chart exports are higher resolution (3x) but only on download
- All animations use GPU-accelerated CSS properties

---

## 🔄 Making Further Customizations

### Change Primary Color
Edit `.streamlit/config.toml`:
```toml
primaryColor = "#your-color-here"
```

Edit `src/msr_em/ui_theme.py`:
```css
--msr-accent: #your-color-here;
```

### Add Custom CSS
Add to the `PRO_CSS` variable in `ui_theme.py`:
```python
PRO_CSS = """
<style>
    /* Existing styles... */

    /* Your custom styles */
    .my-custom-class {
        /* your styles */
    }
</style>
"""
```

### Create New Components
Add functions to `ui_theme.py` following the pattern:
```python
def render_my_component(title: str, data: dict) -> None:
    """Render my custom component."""
    st.markdown(
        f"<div class='my-class'>{escape(title)}</div>",
        unsafe_allow_html=True,
    )
```

---

## 📚 Additional Resources

- **Full Documentation**: See `UI_IMPROVEMENTS.md`
- **Streamlit Docs**: https://docs.streamlit.io
- **Plotly Docs**: https://plotly.com/python/
- **CSS Reference**: https://developer.mozilla.org/en-US/docs/Web/CSS

---

## ✅ Checklist for Your Review

- [ ] Run the app and view the home page
- [ ] Check the dark sidebar theme
- [ ] Hover over cards to see animations
- [ ] Try the Program Dashboard status badges
- [ ] View some charts/plots
- [ ] Test form inputs and buttons
- [ ] Check responsive behavior (resize window)
- [ ] Try new component functions in a page
- [ ] Review the custom scrollbar
- [ ] Export a chart to see high-res output

---

**Enjoy your enhanced, professional MSR Platform!** 🎉

All existing functionality works exactly as before - just with a much more polished appearance.
