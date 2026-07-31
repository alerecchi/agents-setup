---
name: implement-ticket
description: Implement work from a user-provided specification or ticket.
disable-model-invocation: true
---

Guide the user from understanding a ticket through implementing an agreed plan.

At the beginning of the workflow, determine whether the repository is jj-managed. If it is, call the Skill tool with "use-jj" and follow its guidance for repository operations throughout this workflow, including workspace creation after approval.

1. **Understand the ticket and project.** Start by reading the ticket and identifying its requested behavior, acceptance criteria, scope, constraints, and ambiguities. Inspect relevant project context and code to understand the affected areas.

2. **Read the coding standards.** Read `docs/CODING_STANDARDS.md` completely before proposing the implementation plan or editing, and use it to shape the plan. If the file is missing, pause and tell the user; ask whether they want to add or locate it, or proceed without it, and wait for their direction.

3. **Develop the plan with the user.** Explain your understanding of the ticket and propose an implementation approach at both the feature level and the relevant code level. Discuss likely modules or files, interfaces and responsibilities, important behavior and edge cases. When useful, sketch interfaces with declarations or signatures and explanatory comments, such as JSDoc. Keep these sketches non-executable: omit function bodies, conditionals, loops, and algorithmic steps. Include the public test seams that the TDD workflow will exercise, and get the user's agreement on those seams before writing tests.

   Use the discussion to resolve consequential ambiguity and revise the plan as needed. Begin implementation only after the user explicitly agrees that the plan is satisfactory and authorizes you to proceed. After approval, in a jj-managed repository, create a new jj workspace for the implementation by following the already-loaded `use-jj` guidance. Before starting implementation, tell the user the new workspace's name or ID and path. If new information during implementation materially changes the agreed scope or design, return to the user to discuss and agree on the revised plan before proceeding with that change.

4. **Implement with TDD.** Call the Skill tool with "tdd" to implement the agreed requirements, following the project's coding standards and the TDD workflow. Account for every ticket requirement in the implementation.

5. **Explain the result and reflect on planning.** After implementation, explain what changed. Then, if coding revealed an important detail the plan missed and you had to work out, briefly share it as a planning lesson. Keep this reflection focused on what could help the user make stronger plans in the future; omit it when implementation revealed no meaningful planning gap.
