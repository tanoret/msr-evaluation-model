# Debug Guide - BIM Connections & Detail Levels

## Added Debugging Features

I've added comprehensive debugging to help identify the issues:

### 1. Streamlit UI Debug Info

**At the top of the page (after selecting detail level):**
```
🔍 Debug Info - Detail Level: STANDARD | Components: 78 | Interfaces: 156 | Systems: 15
```

This shows:
- Which detail level was selected
- How many components were generated
- How many interfaces (connections) were generated
- How many systems were generated

**Expected values:**
- **Minimal**: 18-22 components, 20-30 interfaces, 7-12 systems
- **Standard**: 50-80 components, 80-150 interfaces, 12-18 systems
- **Detailed**: 100-150 components, 150-250 interfaces, 18-25 systems
- **Comprehensive**: 200+ components, 300+ interfaces, 25+ systems

**If all detail levels show the SAME numbers**, there's a synthesis problem (not rendering problem).

### 2. BIM Tab Debug Info

**In the BIM CAD tab, you'll see:**
```
📊 BIM Data - Passing to renderer: 78 components, 156 interfaces. Open browser console (F12) for detailed logs.
```

This confirms what data is being passed to the 3D renderer.

### 3. Browser Console Logs

**Open the browser developer console (F12 or Cmd+Option+I on Mac)**

You should see:
```javascript
BIM 3D Viewer Debug Info:
Components loaded: 78
Interfaces loaded: 156
First 3 components: [...]
First 3 interfaces: [...]
```

And additional debug comments showing:
```
// Total components in package: 78
// Total interfaces in package: 156
// Components with positions: 78
// Interfaces successfully built: 156
// Skipped interfaces: 0
```

**If "Skipped interfaces" > 0**, you'll see reasons like:
- "No position for source P-201"
- "No component found for target E-220"

## Debugging Steps

### Step 1: Verify Different Detail Levels Generate Different Data

1. Start the app: `streamlit run pages/1_Plant_Designer.py`
2. Select **Minimal** detail level
3. Note the debug info numbers (e.g., "Components: 20")
4. Select **Standard** detail level
5. **The numbers should CHANGE** (e.g., "Components: 78")
6. Select **Comprehensive** detail level
7. **Numbers should increase again** (e.g., "Components: 220")

**If the numbers DON'T change:**
- Problem is in synthesis.py (not generating different outputs)
- Possible Streamlit caching issue
- Try pressing 'C' in terminal to clear cache, then 'R' to rerun

**If the numbers DO change:**
- Synthesis is working correctly
- Problem is in BIM rendering (continue to Step 2)

### Step 2: Check Browser Console for Interface Issues

1. Open browser console (F12)
2. Go to BIM CAD tab
3. Look for the debug output
4. Check **"Interfaces successfully built"** vs **"Skipped interfaces"**

**If Skipped interfaces > 0:**
- Look at the skip reasons
- Common issues:
  - "No position for source X" → Position calculation failed for component X
  - "No component found for X" → Interface references non-existent component

**If Interfaces successfully built = 0:**
- All interfaces are being skipped
- Check if components array is empty
- Check if positions dict is empty

**If Interfaces successfully built > 0 but you don't see pipes:**
- Problem is in Three.js rendering
- Check for JavaScript errors in console
- Pipes might be rendered but not visible (color/size/position issue)

### Step 3: Verify Pipe Creation

In the browser console, after the BIM loads, type:
```javascript
pipeMeshes.length
```

This should show the number of pipe objects created.

**Expected:**
- Should be > 0
- Should roughly equal number of interfaces

**If pipeMeshes.length === 0:**
- Pipes aren't being created
- Check for errors in createPipeline() function

**If pipeMeshes.length > 0 but pipes not visible:**
- Pipes exist but might be:
  - Too small to see
  - Wrong color (same as background)
  - Behind other objects
  - Outside camera view

Try in console:
```javascript
pipeMeshes[0].visible
pipeMeshes.forEach(p => p.visible = true)
```

### Step 4: Check Specific Component Connections

In console, check if specific components exist:
```javascript
components.find(c => c.tag === 'R-100')  // Reactor
components.find(c => c.tag === 'P-200')  // Primary pump
components.find(c => c.tag === 'E-220')  // Heat exchanger
```

Check if their interfaces exist:
```javascript
interfaces.filter(i => i.sourceTag === 'R-100')  // Connections FROM reactor
interfaces.filter(i => i.targetTag === 'R-100')  // Connections TO reactor
```

## Common Issues & Solutions

### Issue 1: Same Component Count for All Detail Levels

**Symptom:** Debug info always shows same numbers regardless of selected level

**Cause:** Synthesis function not being called with correct detail_level parameter

**Solution:**
- Check if Streamlit is caching the result
- Try clearing cache (press 'C' in terminal)
- Check if detail_level variable is actually changing

### Issue 2: Zero Interfaces Built

**Symptom:** "Interfaces successfully built: 0", "Skipped interfaces: 156"

**Possible causes:**
1. **No positions for components:**
   - Check "Components with positions" in debug output
   - Should equal total components
   - If 0, _component_positions() is failing

2. **Component tags don't match interface tags:**
   - Check skip reasons for patterns
   - Might be case sensitivity or formatting issue

**Solution:**
- Check positions dictionary is being built correctly
- Verify component tags match exactly what interfaces reference

### Issue 3: Interfaces Built But Not Visible

**Symptom:** "Interfaces successfully built: 156" but no pipes visible in 3D

**Possible causes:**
1. **Pipes too thin/small**
2. **Pipes same color as background**
3. **Pipes outside camera view**
4. **Three.js rendering issue**

**Solution in console:**
```javascript
// Make pipes thicker
pipeMeshes.forEach(pipe => {
  pipe.children.forEach(child => {
    if (child.geometry) {
      child.scale.set(5, 5, 5);
    }
  });
});

// Change all pipes to bright red
pipeMeshes.forEach(pipe => {
  pipe.children.forEach(child => {
    if (child.material) {
      child.material.color.set(0xff0000);
    }
  });
});
```

### Issue 4: Layer Filtering Not Working

**Symptom:** Unchecking system layers doesn't hide pipes

**Check in console:**
```javascript
systemVisibility  // Should show which systems are visible/hidden
updatePipeVisibility()  // Manually trigger update
```

## What to Report

If issues persist, please provide:

1. **Streamlit debug info** (the line at top showing component/interface counts for each detail level)
2. **Browser console output** (screenshot or copy-paste of the debug section)
3. **Specific symptoms:**
   - "No pipes visible at all"
   - "Some pipes visible but most missing"
   - "All detail levels look identical"
   - "Pipes don't hide when unchecking layers"

This will help pinpoint exactly where the problem is occurring.
