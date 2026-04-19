#!/bin/bash
# Hive Agent — setup
echo "Setting up Hive Agent..."

pip install requests --break-system-packages 2>/dev/null || pip install requests

chmod +x hive.py

# Add alias to bashrc if not already there
ALIAS_LINE="alias hive='python3 $(pwd)/hive.py'"
if ! grep -q "alias hive=" ~/.bashrc; then
    echo "" >> ~/.bashrc
    echo "# Hive Agent" >> ~/.bashrc
    echo "$ALIAS_LINE" >> ~/.bashrc
    echo "✓ Alias added to ~/.bashrc"
    echo "  Run: source ~/.bashrc"
else
    echo "✓ Alias already in ~/.bashrc"
fi

echo ""
echo "Done! Usage:"
echo "  source ~/.bashrc"
echo "  hive"
echo ""
echo "Or directly:"
echo "  python3 hive.py"
