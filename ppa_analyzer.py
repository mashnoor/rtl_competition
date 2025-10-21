#!/usr/bin/env python3
"""
Verilog PPA (Power, Performance, Area) Analyzer using Xilinx Vivado
Requirements: Install Vivado (https://www.xilinx.com/support/download.html)
    - Free Webpack version is sufficient
    - Must source settings64.sh before running this script
"""

import subprocess
import sys
import os
import re
import tempfile
from pathlib import Path


def check_vivado():
    """Check if Vivado is available"""
    try:
        result = subprocess.run(['vivado', '-version'], 
                              capture_output=True, text=True, timeout=10)
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def analyze_ppa(verilog_file, top_module=None, fpga_part='xc7a35tcpg236-1', target_freq_mhz=100, debug=False):
    """
    Analyze PPA metrics from a Verilog file using Vivado
    
    Args:
        verilog_file: Path to .v file
        top_module: Top module name (auto-detect if None)
        fpga_part: Target FPGA part (default: Artix-7 35T)
        target_freq_mhz: Target frequency in MHz
        debug: If True, keep temp files and show more output
    
    Returns:
        dict with PPA metrics
    """
    
    if not os.path.exists(verilog_file):
        print(f"Error: File {verilog_file} not found")
        return None
    
    if not check_vivado():
        print("Error: Vivado not found or not in PATH")
        print("Please install Vivado and source the settings:")
        print("  source /path/to/Vivado/2023.x/settings64.sh")
        return None
    
    # Auto-detect top module if not provided
    if top_module is None:
        top_module = detect_top_module(verilog_file)
        if top_module is None:
            print("Error: Could not auto-detect top module. Please specify it.")
            return None
    
    print(f"Using top module: {top_module}")
    print(f"Target FPGA: {fpga_part}")
    print(f"Target frequency: {target_freq_mhz} MHz")
    
    # Create temporary directory
    tmpdir = tempfile.mkdtemp() if debug else tempfile.mkdtemp()
    
    try:
        project_dir = os.path.join(tmpdir, "ppa_project")
        tcl_script = os.path.join(tmpdir, "analyze.tcl")
        util_rpt = os.path.join(tmpdir, "utilization.rpt")
        timing_rpt = os.path.join(tmpdir, "timing.rpt")
        power_rpt = os.path.join(tmpdir, "power.rpt")
        log_file = os.path.join(tmpdir, "vivado.log")
        
        # Create Vivado TCL script
        target_period_ns = 1000.0 / target_freq_mhz
        
        tcl_content = f"""
# Create project
create_project ppa_analysis {project_dir} -part {fpga_part} -force

# Add Verilog source
add_files {os.path.abspath(verilog_file)}
update_compile_order -fileset sources_1

# Set top module
set_property top {top_module} [current_fileset]

# Run synthesis
puts "\\n========== Starting Synthesis =========="
synth_design -top {top_module} -part {fpga_part}

# Create clock constraint (try to find clock port)
set clk_ports [get_ports -quiet clk]
if {{[llength $clk_ports] > 0}} {{
    create_clock -period {target_period_ns} -name sys_clk [get_ports clk]
    puts "Created clock constraint on port 'clk'"
}} else {{
    puts "Warning: No 'clk' port found, skipping timing constraints"
}}

# Write checkpoint after synthesis
write_checkpoint -force {os.path.join(tmpdir, "post_synth.dcp")}

# Run implementation
puts "\\n========== Starting Implementation =========="
opt_design
place_design
route_design

# Write checkpoint after implementation
write_checkpoint -force {os.path.join(tmpdir, "post_route.dcp")}

# Generate reports
puts "\\n========== Generating Reports =========="

# Utilization report
report_utilization -file {util_rpt}
puts "Utilization report written to {util_rpt}"

# Timing report (only if clock exists)
if {{[llength $clk_ports] > 0}} {{
    report_timing_summary -file {timing_rpt}
    puts "Timing report written to {timing_rpt}"
}}

# Power report
report_power -file {power_rpt}
puts "Power report written to {power_rpt}"

puts "\\n========== Analysis Complete =========="
exit
"""
        
        with open(tcl_script, 'w') as f:
            f.write(tcl_content)
        
        if debug:
            print(f"\nDebug mode: temp directory = {tmpdir}")
            print(f"TCL script: {tcl_script}\n")
        
        # Run Vivado in batch mode
        print("\nRunning Vivado synthesis and implementation...")
        print("This may take 1-3 minutes...\n")
        
        result = subprocess.run(
            ['vivado', '-mode', 'batch', '-source', tcl_script, '-log', log_file],
            capture_output=True,
            text=True,
            timeout=300  # 5 minutes timeout
        )
        
        # Check if reports were generated
        reports_found = {
            'utilization': os.path.exists(util_rpt),
            'timing': os.path.exists(timing_rpt),
            'power': os.path.exists(power_rpt)
        }
        
        if debug or not all([reports_found['utilization'], reports_found['power']]):
            print("\nReport generation status:")
            for report, found in reports_found.items():
                status = "✓" if found else "✗"
                print(f"  {status} {report}")
        
        if not reports_found['utilization']:
            print("\nError: Utilization report not generated")
            if debug:
                print(f"\nVivado output (last 100 lines):")
                print('\n'.join(result.stdout.split('\n')[-100:]))
            return None
        
        # Parse results
        ppa_metrics = {}
        
        # Parse utilization
        with open(util_rpt, 'r') as f:
            util_content = f.read()
            ppa_metrics['area'] = parse_utilization(util_content)
        
        # Parse timing (if available)
        if reports_found['timing']:
            with open(timing_rpt, 'r') as f:
                timing_content = f.read()
                ppa_metrics['performance'] = parse_timing(timing_content, target_freq_mhz)
        else:
            ppa_metrics['performance'] = {'note': 'No timing constraints applied'}
        
        # Parse power
        if reports_found['power']:
            with open(power_rpt, 'r') as f:
                power_content = f.read()
                ppa_metrics['power'] = parse_power(power_content)
        
        if debug:
            print(f"\nKeeping temporary files in: {tmpdir}")
        
        return ppa_metrics
        
    except subprocess.TimeoutExpired:
        print("Error: Vivado execution timeout (>5min)")
        return None
    except Exception as e:
        print(f"Error running Vivado: {e}")
        if debug:
            import traceback
            traceback.print_exc()
        return None
    finally:
        if not debug:
            import shutil
            try:
                shutil.rmtree(tmpdir)
            except:
                pass


def detect_top_module(verilog_file):
    """Try to detect the top module from the Verilog file"""
    try:
        with open(verilog_file, 'r') as f:
            content = f.read()
            # Find all module declarations
            modules = re.findall(r'module\s+(\w+)', content)
            if modules:
                return modules[0]
    except Exception as e:
        print(f"Warning: Could not read file for module detection: {e}")
    return None


def parse_utilization(content):
    """Parse Vivado utilization report"""
    area = {}
    
    # Parse slice logic
    patterns = {
        'LUTs': r'Slice LUTs[^\|]*\|\s*(\d+)',
        'Flip_Flops': r'Slice Registers[^\|]*\|\s*(\d+)',
        'LUT_FF_Pairs': r'LUT as Logic[^\|]*\|\s*(\d+)',
        'CARRY': r'CARRY[48][^\|]*\|\s*(\d+)',
        'F7_Muxes': r'F7 Muxes[^\|]*\|\s*(\d+)',
        'F8_Muxes': r'F8 Muxes[^\|]*\|\s*(\d+)',
    }
    
    for key, pattern in patterns.items():
        match = re.search(pattern, content)
        if match:
            area[key] = int(match.group(1))
    
    # Parse DSPs
    dsp_match = re.search(r'DSPs[^\|]*\|\s*(\d+)', content)
    if dsp_match:
        area['DSPs'] = int(dsp_match.group(1))
    
    # Parse BRAMs
    bram_match = re.search(r'Block RAM Tile[^\|]*\|\s*([\d.]+)', content)
    if bram_match:
        area['BRAMs'] = float(bram_match.group(1))
    
    return area


def parse_timing(content, target_freq_mhz):
    """Parse Vivado timing report"""
    perf = {
        'target_freq_mhz': target_freq_mhz,
        'target_period_ns': 1000.0 / target_freq_mhz
    }
    
    # Parse WNS (Worst Negative Slack)
    wns_match = re.search(r'WNS\(ns\)\s+TNS\(ns\)\s+TNS Failing Endpoints[^\n]*\n[^\n]*\n\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(\d+)', content)
    if wns_match:
        wns = float(wns_match.group(1))
        tns = float(wns_match.group(2))
        failing = int(wns_match.group(3))
        
        perf['WNS_ns'] = wns
        perf['TNS_ns'] = tns
        perf['failing_endpoints'] = failing
        
        # Calculate achieved frequency
        target_period_ns = 1000.0 / target_freq_mhz
        achieved_period_ns = target_period_ns - wns
        if achieved_period_ns > 0:
            perf['achieved_freq_mhz'] = 1000.0 / achieved_period_ns
        else:
            perf['achieved_freq_mhz'] = 0
        
        perf['timing_met'] = (wns >= 0)
    
    return perf


def parse_power(content):
    """Parse Vivado power report"""
    power = {}
    
    # Parse total power
    total_match = re.search(r'Total On-Chip Power \(W\)[^\|]*\|\s*([\d.]+)', content)
    if total_match:
        power['total_W'] = float(total_match.group(1))
    
    # Parse dynamic power
    dynamic_match = re.search(r'Dynamic \(W\)[^\|]*\|\s*([\d.]+)', content)
    if dynamic_match:
        power['dynamic_W'] = float(dynamic_match.group(1))
    
    # Parse static/leakage power
    static_match = re.search(r'Device Static \(W\)[^\|]*\|\s*([\d.]+)', content)
    if static_match:
        power['static_W'] = float(static_match.group(1))
    
    # Parse confidence level
    confidence_match = re.search(r'Confidence Level\s*:\s*(\w+)', content)
    if confidence_match:
        power['confidence'] = confidence_match.group(1)
    
    return power


def print_ppa_report(metrics, verilog_file):
    """Print formatted PPA report"""
    print("\n" + "="*70)
    print(f"VIVADO PPA ANALYSIS REPORT: {os.path.basename(verilog_file)}")
    print("="*70)
    
    if metrics is None:
        print("Analysis failed - no metrics available")
        return
    
    # AREA
    print("\n📊 AREA METRICS (FPGA Resources):")
    print("-" * 70)
    area = metrics.get('area', {})
    
    if area:
        if 'LUTs' in area:
            print(f"  LUTs (Look-Up Tables):    {area['LUTs']:>10}")
        if 'Flip_Flops' in area:
            print(f"  Flip-Flops (Registers):   {area['Flip_Flops']:>10}")
        if 'DSPs' in area:
            print(f"  DSP Blocks:               {area['DSPs']:>10}")
        if 'BRAMs' in area:
            print(f"  Block RAMs:               {area['BRAMs']:>10.1f}")
        if 'CARRY' in area and area['CARRY'] > 0:
            print(f"  Carry Chains:             {area['CARRY']:>10}")
        
        # Calculate rough gate equivalent
        lut_gates = area.get('LUTs', 0) * 6
        ff_gates = area.get('Flip_Flops', 0) * 8
        total_gate_equiv = lut_gates + ff_gates
        if total_gate_equiv > 0:
            print(f"\n  Estimated Gate Equivalent: {total_gate_equiv:>9} gates")
    else:
        print("  No area metrics available")
    
    # PERFORMANCE
    print("\n⚡ PERFORMANCE METRICS (Timing):")
    print("-" * 70)
    perf = metrics.get('performance', {})
    
    if 'note' in perf:
        print(f"  Note: {perf['note']}")
    elif perf:
        if 'target_freq_mhz' in perf:
            print(f"  Target Frequency:         {perf['target_freq_mhz']:>10.2f} MHz")
            print(f"  Target Period:            {perf['target_period_ns']:>10.3f} ns")
        
        if 'achieved_freq_mhz' in perf:
            achieved = perf['achieved_freq_mhz']
            print(f"  Achieved Frequency:       {achieved:>10.2f} MHz")
        
        if 'WNS_ns' in perf:
            wns = perf['WNS_ns']
            status = "✓ MET" if wns >= 0 else "✗ VIOLATED"
            print(f"  Worst Negative Slack:     {wns:>10.3f} ns  [{status}]")
        
        if 'TNS_ns' in perf:
            print(f"  Total Negative Slack:     {perf['TNS_ns']:>10.3f} ns")
        
        if 'failing_endpoints' in perf:
            print(f"  Failing Endpoints:        {perf['failing_endpoints']:>10}")
        
        if 'timing_met' in perf:
            timing_status = "PASS ✓" if perf['timing_met'] else "FAIL ✗"
            print(f"\n  Overall Timing Status:    {timing_status}")
    else:
        print("  No performance metrics available")
    
    # POWER
    print("\n🔋 POWER METRICS:")
    print("-" * 70)
    power = metrics.get('power', {})
    
    if power:
        if 'total_W' in power:
            print(f"  Total On-Chip Power:      {power['total_W']:>10.4f} W")
        if 'dynamic_W' in power:
            print(f"  Dynamic Power:            {power['dynamic_W']:>10.4f} W")
        if 'static_W' in power:
            print(f"  Static Power:             {power['static_W']:>10.4f} W")
        if 'confidence' in power:
            print(f"  Confidence Level:         {power['confidence']:>10}")
    else:
        print("  No power metrics available")
    
    # Summary Score
    print("\n" + "="*70)
    print("PPA SUMMARY:")
    print("-" * 70)
    
    if area and area.get('LUTs', 0) > 0:
        lut_gates = area.get('LUTs', 0) * 6
        ff_gates = area.get('Flip_Flops', 0) * 8
        total_gate_equiv = lut_gates + ff_gates
        print(f"  Area Score:      {total_gate_equiv:>10} gate-equiv (lower is better)")
    
    if perf and 'achieved_freq_mhz' in perf and 'target_freq_mhz' in perf:
        freq_ratio = (perf['achieved_freq_mhz'] / perf['target_freq_mhz']) * 100
        print(f"  Perf Score:      {freq_ratio:>10.1f}% of target (higher is better)")
    
    if power and 'total_W' in power:
        print(f"  Power Score:     {power['total_W']:>10.4f} W (lower is better)")
    
    print("="*70 + "\n")


def main():
    if len(sys.argv) < 2:
        print("Usage: python ppa_analyzer.py <verilog_file.v> [top_module] [fpga_part] [freq_mhz] [--debug]")
        print("\nExample: python ppa_analyzer.py counter.v counter xc7a35tcpg236-1 100")
        print("\nCommon FPGA parts:")
        print("  xc7a35tcpg236-1  - Artix-7 35T (default)")
        print("  xc7a100tcsg324-1 - Artix-7 100T")
        print("  xc7k70tfbg676-1  - Kintex-7 70T")
        print("  xc7z020clg484-1  - Zynq-7000")
        print("\nAdd --debug flag to keep temp files and see more output")
        sys.exit(1)
    
    # Parse arguments
    verilog_file = sys.argv[1]
    debug = '--debug' in sys.argv
    
    # Remove --debug from argv for easier parsing
    args = [a for a in sys.argv[2:] if a != '--debug']
    
    top_module = args[0] if len(args) > 0 else None
    fpga_part = args[1] if len(args) > 1 else 'xc7a35tcpg236-1'
    target_freq = int(args[2]) if len(args) > 2 else 100
    
    print(f"\nAnalyzing {verilog_file} with Vivado...")
    metrics = analyze_ppa(verilog_file, top_module, fpga_part, target_freq, debug)
    print_ppa_report(metrics, verilog_file)


if __name__ == "__main__":
    main()
