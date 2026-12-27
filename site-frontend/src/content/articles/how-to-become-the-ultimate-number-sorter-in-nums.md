---
title: 🎲 How to become the ultimate number sorter in Nums!
description: '@numsgg is a skill based strategy game of placing 18 randomly generated
  numbers between 1 and 999 into an ascending order on the board. Built with...'
pubDate: '2026-04-03'
author: Nexonik⚔️
authorHandle: Nexonik
sourceUrl: https://x.com/Nexonik/status/2039995899997245862
sourceName: X
tags:
- Nums
- Guide
coverImage: https://pbs.twimg.com/media/HE-EUk_aYAAHqkN.jpg
draft: false
---

[@numsgg](https://x.com/numsgg) is a skill based strategy game of placing 18 randomly generated numbers between 1 and 999 into an ascending order on the board. Built with [@ohayo_dojo](https://x.com/ohayo_dojo) and deployed on Starknet.

On the surface, it looks like a cruel, RNG-heavy slot machine. You draw a random number, place it in a slot, and pray the next one doesn’t bust your run. But what if I told you there are ways to significantly improve your ordering?

Let’s break down the core mechanics, and then look at the gigabrain optimizations that turn this "game of chance" into a highly strategic puzzle. 🧵👇

**🟢 The Basics: How the Game Works**

The goal of [@numsgg](https://x.com/numsgg) is simple:

- **The Board:** You have 18 empty slots.
- **The Draw:** The game feeds you random numbers between 1 and 999.
- **The Rule:** Every number you place MUST be in ascending order from left to right. Once placed, it cannot be moved by the player.
- **The End:** If you draw a number that cannot be placed without breaking the ascending sequence, and you have no power-ups remaining - Game Over.

**🪤 The Tools: Traps & Power-ups**

Before you start interacting with the board, you need to know what you're working with.

<figure class="my-6">
<img src="https://pbs.twimg.com/media/HE-ClIaXQAA6ckH.png" alt="Starting board example" loading="lazy" class="w-full border-4 border-black" />
<figcaption class="font-mono text-xs text-slate-600 mt-2 text-center">Starting board example</figcaption>
</figure>

**Traps** spawn randomly at the start of the game. They trigger automatically when you place a tile on them:

- **Bomb 💣:** Rerolls the closest set numbers in both directions.
- **Lucky 🎲:** Rerolls the number after you place it.
- **Magnet 🧲:** Pulls the two nearest set numbers closer.
- **Windy 💨:** Pushes the two nearest set numbers away.
- **UFO 🛸:** Moves the tile to a random slot.

**Power-ups** are your safety nets. As you fill slots, you hit "Gem" milestones that let you choose a lifeline between the 2 offered options from the power-ups pool:

- **Swap🔀:** Trades your current number for the "Up Next" number.
- **Mirror🪞:** Flips your number to its opposite (1000 minus your drawn number).
- **Halve/Double**✖️***:*** Divides or multiplies your number by two.
- **Boost High/Low📈:** Discards your number for a strictly higher or lower one.
- **Reroll🎲:** A pure, random do-over.

<figure class="my-6">
<img src="https://pbs.twimg.com/media/HE-DdEAaUAAz7DZ.png" alt="Power-up decision example" loading="lazy" class="w-full border-4 border-black" />
<figcaption class="font-mono text-xs text-slate-600 mt-2 text-center">Power-up decision example</figcaption>
</figure>

**🧠 The Masterclass: Gigabrain Optimizations**

Most beginners play reactively—drawing and dropping. That’s how you lose. Here is how you engineer the board to neutralize bad luck.

**📐 The Column Compass (Rule of 55)**

The board is structured in 4 columns of 5 slots. With the first and last slots permanently locked at 1 and 999, you have 18 playable slots. Mathematically, each slot represents a jump of roughly 55. Use the visual columns as your placement guide:

- **Column 1 (4 slots):** 1 - 275
- **Column 2 (5 slots):** 300 - 550
- **Column 3 (5 slots):** 600 - 825
- **Column 4 (4 slots):** 850 - 999

These are just general placement guidelines. Since no game is the same, you need to dynamically adjust your approach based on the locations of the traps, numbers placed in previous rounds and the number that’s coming up next.

**🛑 The "One-Space" Survival Rule**

It is generally critical to leave at least 1 empty space between placed numbers whenever possible. If you place a 400 and a 420 directly adjacent to each other, drawing a random 410 will instantly bust your run if you don't have power-ups.

**👀 Weaponize "The Peek"**

You always see your *Current* number and the *Up Next* number. This isn’t just helpful from the placement planning perspective, but also allows you to strategize around using the power-up this round or saving it for later.

**⚙️ Traps Are Tools, Not Hazards**

Because the game will *never* allow an illegal (out-of-order) board state, trap mechanics are physically bound by the numbers around them. This can be exploited!

- **Disarm the Bomb 💣:** If you trigger a Bomb *before* you place any numbers on the board, it blows up empty space. Keep in mind that the number doesn’t have to be directly adjacent to the bomb, it gets rerolled even if there are empty spaces in between.
- **Box the Lucky 🎲:** The Lucky trap rerolls entirely randomly *between* the nearest set tiles. If you deliberately set the numbers immediately before and after it (e.g., locking in a 600 and a 650), any draw you throw on the Lucky trap is mathematically forced to safely roll between 601 and 649.
- **Trap the UFO 🛸:** The UFO moves your tile to a random *legal* slot. If you deliberately fill the board so there is only ONE legal slot left for your drawn number, the UFO's randomness is nullified.
- **Windy Barriers💨:** The Windy trap pushes the closest numbers one slot away from itself as long as there’s room available. If there are 2 numbers next to each other in any direction, they don’t get moved at all, because the closer number doesn’t have a free slot to move there and the Wind trap is not strong enough to push multiple numbers in the same direction.

**💰 Stakes & Rewards**

Nums isn't just about ordering numbers, it's also about maximizing your returns.

<figure class="my-6">
<img src="https://pbs.twimg.com/media/HE-C9HIaUAAQJ_E.png" alt="Nums ticket purchase UI" loading="lazy" class="w-full border-4 border-black" />
<figcaption class="font-mono text-xs text-slate-600 mt-2 text-center">Nums ticket purchase UI</figcaption>
</figure>

- **Entry Bundles:** You can buy single games or grab bundles (up to 10 entries) to increase the reward multiplier.
- **The Multiplier:** When you start, a dynamic reward multiplier locks in based on your starting stake, current token supply, and global player performance.
- **The Payout:** When the game ends, your final reward is automatically calculated on-chain based on how many slots you filled multiplied by your locked multiplier. The further you get, the bigger the bag. Rewards are credited directly to your wallet.

Don’t blame RNG! Use the completely free Practice Mode, test these gigabrain strats, and watch your payouts skyrocket 🚀
